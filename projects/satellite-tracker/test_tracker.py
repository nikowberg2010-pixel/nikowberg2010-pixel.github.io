from datetime import datetime, timezone
from sgp4.api import Satrec
from app import SAMPLE_TLE, elevation, position
def test_sample_position_is_in_low_earth_orbit():
    sat=Satrec.twoline2rv(*SAMPLE_TLE)
    pos=position(sat,datetime(2024,1,1,12,tzinfo=timezone.utc))
    assert 300 < pos['alt_km'] < 500
    assert -90 <= elevation(pos,38.8943,-77.4311) <= 90

def test_elevation_overhead_and_antipode():
    assert elevation({'lat':38.8943,'lon':-77.4311,'alt_km':420},38.8943,-77.4311)==90
    assert elevation({'lat':-38.8943,'lon':102.5689,'alt_km':420},38.8943,-77.4311) < -80

def test_offline_iss_fails_loudly_instead_of_stale_position(monkeypatch):
    import app, pytest
    def offline(norad): raise RuntimeError('offline')
    monkeypatch.setattr(app,'fetch_tle',offline)
    with pytest.raises(RuntimeError):
        app.track('ISS (ZARYA)',38.8943,-77.4311)

def test_observer_coordinates_validated():
    import app, pytest
    with pytest.raises(ValueError):
        app.track('ISS (ZARYA)',999,0)

def test_compass_directions_cardinal_and_dateline():
    import app
    obs=(38.8943,-77.4311)
    assert app.direction({'lat':50,'lon':-77.4311},*obs)=={'azimuth_deg':0.0,'compass':'N'}
    assert app.direction({'lat':20,'lon':-77.4311},*obs)['compass']=='S'
    assert app.direction({'lat':38.8943,'lon':-60},*obs)['compass']=='E'
    assert app.direction({'lat':38.8943,'lon':-95},*obs)['compass']=='W'
    # Crossing the dateline eastward is a short hop east, not west around.
    assert app.direction({'lat':0,'lon':-179},0,179)=={'azimuth_deg':90.0,'compass':'E'}
    assert app.compass_point(359)=='N' and app.compass_point(45)=='NE'

def test_passes_carry_rise_peak_set_directions(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        # Sweep west to east across the observer so one pass occurs.
        return {'lat':38.8943,'lon':-95+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    assert result['current']['compass'] in app.COMPASS_POINTS
    assert result['passes'], 'synthetic sweep should produce a pass'
    p=result['passes'][0]
    for key in ('start_direction','peak_direction','end_direction'):
        assert 0<=p[key]['azimuth_deg']<360
        assert p[key]['compass'] in app.COMPASS_POINTS
    # It rises in the west half of the sky and sets in the east half.
    assert p['start_direction']['azimuth_deg']>180
    assert p['end_direction']['azimuth_deg']<180

def test_slant_range_overhead_horizon_and_antipode():
    import app
    obs=(38.8943,-77.4311)
    # Overhead, distance from you is just the altitude.
    assert app.slant_range_km({'lat':obs[0],'lon':obs[1],'alt_km':420},*obs)==420.0
    # A satellite on your horizon (about 20 degrees of central angle for
    # ISS altitude) is well over twice as far away as one overhead.
    horizon=app.slant_range_km({'lat':obs[0]+20,'lon':obs[1],'alt_km':420},*obs)
    assert 2000 < horizon < 2600
    assert app.elevation({'lat':obs[0]+20,'lon':obs[1],'alt_km':420},*obs) > -5
    # Antipode is roughly an Earth diameter plus altitude away.
    far=app.slant_range_km({'lat':-obs[0],'lon':102.5689,'alt_km':420},*obs)
    assert 12500 < far < 13500

def test_current_and_passes_carry_slant_range(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-95+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    assert result['current']['slant_range_km']>420
    assert result['passes']
    peak=result['passes'][0]['peak_slant_range_km']
    # Closest approach in a good pass is nearer than the horizon distance.
    assert 420 <= peak < 2000

def test_pass_quality_rating():
    from app import pass_quality
    assert pass_quality(75,6).startswith('excellent')
    assert pass_quality(45,4).startswith('good')
    assert pass_quality(30,3).startswith('fair')
    assert pass_quality(15,2).startswith('low')
    # A high but very short pass is good, not excellent.
    assert pass_quality(70,3).startswith('good')

def test_doppler_shift_sign_and_size():
    import app, pytest
    # Approaching at 7 km/s range rate raises a 145.8 MHz downlink by
    # about 3.4 kHz. Receding lowers it by the same amount.
    assert 3.3 < app.doppler_shift_khz(145.8,-7) < 3.5
    assert -3.5 < app.doppler_shift_khz(145.8,7) < -3.3
    assert app.doppler_shift_khz(145.8,0)==0
    # Higher frequency means proportionally bigger shift.
    assert app.doppler_shift_khz(437,-7) > 2.9*app.doppler_shift_khz(145.8,-7)
    est=app.doppler_estimate(145.8,-7)
    assert est['received_mhz']>145.8 and 'approaching' in est['doppler_direction']
    assert 'receding' in app.doppler_estimate(145.8,7)['doppler_direction']
    assert 'closest approach' in app.doppler_estimate(145.8,0)['doppler_direction']
    with pytest.raises(ValueError):
        app.doppler_shift_khz(0,-7)

def test_track_carries_doppler(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    def fake_position(sat,dt):
        # Time based sweep west to east, repeating every 3 hours, so the
        # Doppler samples 30 seconds either side see real approach and
        # recession instead of call count artefacts.
        phase=(dt.timestamp()/60)%180
        return {'lat':38.8943,'lon':-140+phase*0.7,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    assert result['current']['downlink_mhz']==145.8
    assert 'doppler_shift_khz' in result['current']
    assert result['passes']
    # Synthetic sweep runs west to east, so it approaches then recedes
    # and the Doppler sign flips across a full pass. The first pass in
    # the window can already be under way when the test runs, depending
    # on the clock, so check a pass that starts at rise instead of
    # assuming passes[0] is one.
    full=[p for p in result['passes'] if p['doppler_start']['doppler_shift_khz']>0]
    assert full, 'a full west to east pass should start approaching'
    p=full[0]
    assert p['doppler_end']['doppler_shift_khz']<0
    assert abs(p['doppler_peak']['doppler_shift_khz'])<=abs(p['doppler_start']['doppler_shift_khz'])

def test_horizon_footprint_from_altitude():
    import app, math, pytest
    # ISS altitude: horizon about 20 degrees of central angle away,
    # footprint radius over 2000 km, yet only about 3 percent of the
    # surface is in view at once.
    iss=app.horizon_footprint(420)
    assert 19 < iss['horizon_central_angle_deg'] < 21
    assert 2100 < iss['horizon_footprint_radius_km'] < 2400
    assert 2.5 < iss['visible_earth_fraction_pct'] < 3.5
    # Ground level sees nothing, higher always sees more.
    ground=app.horizon_footprint(0)
    assert ground['horizon_footprint_radius_km']==0
    assert ground['visible_earth_fraction_pct']==0
    assert app.horizon_footprint(850)['visible_earth_fraction_pct']>iss['visible_earth_fraction_pct']
    # Geostationary altitude sees a bit over 42 percent, never half,
    # because the horizon curves away before the equator of the view.
    geo=app.horizon_footprint(35786)
    assert 41 < geo['visible_earth_fraction_pct'] < 44
    assert geo['horizon_central_angle_deg']<90
    # Cap fraction identity: alt / (2 * (Re + alt)).
    assert abs(iss['visible_earth_fraction_pct']-100*420/(2*(6371+420)))<0.01
    with pytest.raises(ValueError):
        app.horizon_footprint(-10)

def test_track_carries_horizon_footprint(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    assert result['current']['horizon_footprint_radius_km']==app.horizon_footprint(420)['horizon_footprint_radius_km']
    assert result['current']['visible_earth_fraction_pct']>0

def _lat_lon_from_eci(vec,dt):
    import app, math
    lat=math.degrees(math.asin(vec[2]/math.sqrt(sum(c*c for c in vec))))
    lon=math.degrees(math.atan2(vec[1],vec[0])-app.gmst(dt))
    return {'lat':lat,'lon':(lon+180)%360-180,'alt_km':420}

def test_eclipse_status_sunlit_and_shadow():
    import app, math, pytest
    from datetime import datetime, timezone
    # Solstice check on the Sun model itself, independent of the shadow.
    june=app.sun_direction_eci(datetime(2026,6,21,12,tzinfo=timezone.utc))
    dec=app.sun_direction_eci(datetime(2026,12,21,12,tzinfo=timezone.utc))
    assert math.degrees(math.asin(june[2]))>22
    assert math.degrees(math.asin(dec[2]))<-22
    dt=datetime(2026,12,23,0,0,tzinfo=timezone.utc)
    sun=app.sun_direction_eci(dt)
    noon=_lat_lon_from_eci(sun,dt)
    midnight=_lat_lon_from_eci(tuple(-c for c in sun),dt)
    lit=app.eclipse_status(noon,dt)
    assert lit['sunlit'] and lit['eclipse_status']=='sunlit'
    assert lit['shadow_margin_km']<0
    dark=app.eclipse_status(midnight,dt)
    assert not dark['sunlit'] and dark['eclipse_status']=='in earth shadow'
    # Dead centre of the shadow at ISS altitude is a full Earth radius in.
    assert dark['shadow_margin_km']>6000
    assert 'not visible' in dark['eclipse_verdict']
    with pytest.raises(ValueError):
        app.eclipse_status({'lat':0,'lon':0,'alt_km':-5},dt)

def test_eclipse_status_near_shadow_edge_is_not_called():
    import app, math
    from datetime import datetime, timezone
    dt=datetime(2026,12,23,0,0,tzinfo=timezone.utc)
    sun=app.sun_direction_eci(dt)
    anti=tuple(-c for c in sun)
    # Any unit vector perpendicular to the Sun line.
    seed=(0,0,1) if abs(sun[2])<0.9 else (0,1,0)
    cross=(anti[1]*seed[2]-anti[2]*seed[1],anti[2]*seed[0]-anti[0]*seed[2],
           anti[0]*seed[1]-anti[1]*seed[0])
    norm=math.sqrt(sum(c*c for c in cross)); perp=tuple(c/norm for c in cross)
    # Angle from the antisolar axis where perpendicular distance equals
    # one Earth radius at 420 km altitude: right on the shadow edge.
    angle=math.asin(6371/6791)
    vec=tuple(anti[i]*math.cos(angle)+perp[i]*math.sin(angle) for i in range(3))
    edge=app.eclipse_status(_lat_lon_from_eci(vec,dt),dt)
    assert edge['eclipse_status']=='near shadow edge'
    assert abs(edge['shadow_margin_km'])<=50

def test_track_carries_eclipse_status(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-95+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    assert result['current']['eclipse_status'] in ('sunlit','in earth shadow','near shadow edge')
    assert result['passes']
    assert 'peak_eclipse' in result['passes'][0]
    assert isinstance(result['passes'][0]['peak_eclipse']['sunlit'],bool)

def test_orbital_period_estimate_from_altitude():
    import app, pytest
    # ISS altitude: about 93 minutes per orbit, over 15 orbits a day,
    # ground track shifting roughly 23 degrees west each orbit.
    iss=app.orbital_period_estimate(420)
    assert 92 < iss['orbital_period_min'] < 94
    assert 15.3 < iss['orbits_per_day'] < 15.7
    assert 22.5 < iss['ground_track_shift_deg_per_orbit'] < 24
    # Higher is slower, always, which is Kepler third law.
    assert app.orbital_period_estimate(850)['orbital_period_min']>iss['orbital_period_min']
    assert app.orbital_period_estimate(850)['orbits_per_day']<iss['orbits_per_day']
    # Geostationary altitude takes one sidereal day, so the ground
    # track shift is a full turn and it hangs over one longitude.
    geo=app.orbital_period_estimate(35786)
    assert 1430 < geo['orbital_period_min'] < 1442
    assert abs(geo['orbits_per_day']-1)<0.01
    assert abs(geo['ground_track_shift_deg_per_orbit']-360)<1
    # Even skimming the surface takes about 84 minutes. No orbit is
    # faster than that around Earth, whatever the engine.
    assert 83 < app.orbital_period_estimate(0)['orbital_period_min'] < 86
    with pytest.raises(ValueError):
        app.orbital_period_estimate(-10)

def test_track_carries_orbital_period(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    assert result['current']['orbital_period_min']==app.orbital_period_estimate(420)['orbital_period_min']
    assert result['current']['orbits_per_day']>15
    assert result['current']['ground_track_shift_deg_per_orbit']>20

def test_observer_sun_elevation_and_twilight_bands():
    import app, pytest
    from datetime import datetime, timezone
    obs=(38.8943,-77.4311)
    # Chantilly on Dec 23: Sun well up at noon Eastern, just below
    # the horizon at 5 PM, deep below it at midnight.
    noon=app.observer_sun_elevation_deg(*obs,datetime(2026,12,23,17,tzinfo=timezone.utc))
    assert 25 < noon < 30
    assert app.sky_darkness(noon)=='daylight'
    evening=app.observer_sun_elevation_deg(*obs,datetime(2026,12,23,22,tzinfo=timezone.utc))
    assert -4 < evening < 0
    assert app.sky_darkness(evening)=='civil twilight'
    midnight=app.observer_sun_elevation_deg(*obs,datetime(2026,12,24,5,tzinfo=timezone.utc))
    assert midnight < -60
    assert app.sky_darkness(midnight)=='night'
    # Standard twilight bands, checked away from the boundaries.
    assert app.sky_darkness(5)=='daylight'
    assert app.sky_darkness(-3)=='civil twilight'
    assert app.sky_darkness(-9)=='nautical twilight'
    assert app.sky_darkness(-15)=='astronomical twilight'
    assert app.sky_darkness(-30)=='night'
    # Poles track solar declination: Sun up in June, down in December.
    assert app.observer_sun_elevation_deg(90,0,datetime(2026,6,21,12,tzinfo=timezone.utc))>22
    assert app.observer_sun_elevation_deg(90,0,datetime(2026,12,21,12,tzinfo=timezone.utc))<-22
    with pytest.raises(ValueError):
        app.observer_sun_elevation_deg(999,0,datetime(2026,12,23,tzinfo=timezone.utc))

def test_visibility_verdict_needs_sunlit_and_dark_sky():
    import app
    from datetime import datetime, timezone
    obs=(38.8943,-77.4311)
    overhead={'lat':obs[0],'lon':obs[1],'alt_km':420}
    # Noon: sunlit but the sky is far too bright.
    noon=app.visibility_assessment(overhead,datetime(2026,12,23,17,tzinfo=timezone.utc),*obs,elevation_deg=90)
    assert not noon['likely_visible'] and 'too bright' in noon['visibility_verdict']
    # 6 PM Eastern: Sun 12.8 degrees down and the overhead satellite
    # is still sunlit, so the verdict flips to likely visible.
    dusk=app.visibility_assessment(overhead,datetime(2026,12,23,23,tzinfo=timezone.utc),*obs,elevation_deg=90)
    assert dusk['observer_sun_elevation_deg']==-12.8
    assert dusk['likely_visible'] and 'likely visible' in dusk['visibility_verdict']
    # Midnight: darkest sky of all, but the satellite is eclipsed.
    night=app.visibility_assessment(overhead,datetime(2026,12,24,5,tzinfo=timezone.utc),*obs,elevation_deg=90)
    assert not night['likely_visible'] and 'Earth shadow' in night['visibility_verdict']
    # Below the horizon beats every other condition.
    below=app.visibility_assessment(overhead,datetime(2026,12,23,23,tzinfo=timezone.utc),*obs,elevation_deg=-5)
    assert not below['likely_visible'] and 'below your horizon' in below['visibility_verdict']

def test_track_carries_visibility(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-95+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    assert -90 <= result['current']['observer_sun_elevation_deg'] <= 90
    assert result['current']['sky_darkness'] in ('daylight','civil twilight','nautical twilight','astronomical twilight','night')
    assert isinstance(result['current']['likely_visible'],bool)
    assert result['passes']
    peak=result['passes'][0]['peak_visibility']
    assert isinstance(peak['likely_visible'],bool)
    assert peak['visibility_verdict']

def test_sub_satellite_point_and_ground_distance():
    import app, pytest
    obs=(38.8943,-77.4311)
    # Directly overhead Chantilly: formatted with hemispheres, ground
    # distance zero, even though the satellite itself is 420 km up.
    # That gap between ground distance and slant range is the point.
    over=app.sub_satellite_point({'lat':obs[0],'lon':obs[1]},*obs)
    assert over['subpoint_formatted']=='38.9° N, 77.4° W'
    assert over['ground_distance_to_subpoint_km']==0
    assert over['nearly_overhead'] is True
    # Ten degrees of latitude north is about 1112 km on the ground.
    north=app.sub_satellite_point({'lat':obs[0]+10,'lon':obs[1]},*obs)
    assert north['ground_distance_to_subpoint_km']==1112
    assert north['nearly_overhead'] is False
    # The antipode is half the circumference away, about 20015 km,
    # and southern and eastern hemispheres format correctly.
    anti=app.sub_satellite_point({'lat':-obs[0],'lon':102.5689},*obs)
    assert anti['subpoint_formatted']=='38.9° S, 102.6° E'
    assert abs(anti['ground_distance_to_subpoint_km']-20015)<2
    with pytest.raises(ValueError):
        app.sub_satellite_point({'lat':999,'lon':0},*obs)

def test_track_carries_subpoint(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-95+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    assert result['current']['subpoint_formatted'].endswith('W')
    assert result['current']['ground_distance_to_subpoint_km']>=0
    assert result['passes']
    peak=result['passes'][0]['peak_subpoint']
    assert peak['ground_distance_to_subpoint_km']>=0
    assert '°' in peak['subpoint_formatted']

def test_eclipse_fraction_per_orbit():
    import app, pytest
    # ISS altitude with the Sun in the orbit plane: about 39 percent
    # of each 93 minute orbit is darkness, roughly 36 minutes. That is
    # the battery sizing number behind the right now shadow check.
    iss=app.eclipse_fraction_estimate(420,0)
    assert iss['eclipse_fraction_pct']==38.7
    assert iss['eclipse_minutes_per_orbit']==36.0
    assert iss['max_eclipse_fraction_pct']==38.7
    assert 'near maximum' in iss['eclipse_season_verdict']
    # Tilting the Sun out of the orbit plane shortens each eclipse,
    # and past about 70 degrees of beta at this altitude the satellite
    # misses the shadow entirely and stays sunlit all the way around.
    assert app.eclipse_fraction_estimate(420,30)['eclipse_fraction_pct']==36.9
    partial=app.eclipse_fraction_estimate(420,60)
    assert partial['eclipse_fraction_pct']==25.7
    assert 'partial' in partial['eclipse_season_verdict']
    none=app.eclipse_fraction_estimate(420,75)
    assert none['eclipse_fraction_pct']==0.0
    assert none['eclipse_minutes_per_orbit']==0.0
    assert 'no eclipse' in none['eclipse_season_verdict']
    # Higher orbits spend a smaller share in shadow, but each eclipse
    # lasts longer in minutes because the orbit itself is longer.
    # Geostationary altitude is under 5 percent, yet about 69 minutes.
    geo=app.eclipse_fraction_estimate(35786,0)
    assert geo['eclipse_fraction_pct']==4.8
    assert 65 < geo['eclipse_minutes_per_orbit'] < 75
    # Skimming the surface would be half the orbit in shadow.
    assert app.eclipse_fraction_estimate(0,0)['eclipse_fraction_pct']==50.0
    # No beta angle means the labeled maximum, not a silent guess.
    unknown=app.eclipse_fraction_estimate(420)
    assert unknown['eclipse_fraction_pct']==unknown['max_eclipse_fraction_pct']
    assert unknown['orbit_beta_angle_deg'] is None
    assert 'maximum possible' in unknown['eclipse_season_verdict']
    with pytest.raises(ValueError):
        app.eclipse_fraction_estimate(-10,0)
    with pytest.raises(ValueError):
        app.eclipse_fraction_estimate(420,120)

def test_orbit_beta_angle_from_tle_plane():
    import app, pytest
    from datetime import datetime, timezone
    def line2(inclination,raan):
        return f"2 25544 {inclination:8.4f} {raan:8.4f} 0006703  69.9862  25.2906 15.49560532    10"
    # An equatorial orbit plane contains the equator, so beta is just
    # the Sun declination: about plus 23 degrees at June solstice and
    # minus 23 at December solstice.
    june=app.orbit_beta_angle_deg(line2(0,0),datetime(2026,6,21,12,tzinfo=timezone.utc))
    dec=app.orbit_beta_angle_deg(line2(0,0),datetime(2026,12,21,12,tzinfo=timezone.utc))
    assert 22 < june < 24
    assert -24 < dec < -22
    # The sample ISS plane sits at a large beta magnitude on these
    # dates, so its eclipse share is well under the maximum.
    beta=app.orbit_beta_angle_deg(app.SAMPLE_TLE[1],datetime(2024,1,1,12,tzinfo=timezone.utc))
    assert beta==-68.6
    share=app.eclipse_fraction_estimate(420,beta)
    assert 0 < share['eclipse_fraction_pct'] < share['max_eclipse_fraction_pct']/2
    with pytest.raises(ValueError):
        app.orbit_beta_angle_deg('not a tle line',datetime(2026,12,23,tzinfo=timezone.utc))

def test_track_carries_eclipse_fraction(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    current=result['current']
    assert current['max_eclipse_fraction_pct']==38.7
    assert 0 <= current['eclipse_fraction_pct'] <= current['max_eclipse_fraction_pct']
    assert current['eclipse_minutes_per_orbit']>=0
    assert -90 <= current['orbit_beta_angle_deg'] <= 90
    assert current['eclipse_season_verdict']

def test_signal_light_time_from_slant_range():
    import app, pytest
    # ISS altitude straight overhead: 420 km at light speed is about
    # 1.4 ms one way, which is why voice contacts feel instant.
    overhead=app.signal_light_time(420)
    assert overhead['signal_one_way_ms']==1.4
    assert overhead['signal_round_trip_ms']==2.8
    assert 'effectively instant' in overhead['signal_delay_verdict']
    # Near the horizon the same satellite is over 2000 km away in
    # slant range, so the delay grows several times over even though
    # the altitude never changed.
    obs=(38.8943,-77.4311)
    low_slant=app.slant_range_km({'lat':obs[0]+20,'lon':obs[1],'alt_km':420},*obs)
    low=app.signal_light_time(low_slant)
    assert low['signal_one_way_ms']>5*overhead['signal_one_way_ms']
    assert 'instant to a human ear' in low['signal_delay_verdict']
    # Geostationary distance is a different world: about 119 ms one
    # way and roughly a quarter second round trip, the familiar
    # satellite link pause, set by light speed and not equipment.
    geo=app.signal_light_time(35786)
    assert geo['signal_one_way_ms']==119.37
    assert geo['signal_round_trip_ms']==238.74
    assert 'geostationary scale lag' in geo['signal_delay_verdict']
    # Round trip is always twice one way, and delay scales linearly
    # with distance because it is just range over c.
    assert abs(app.signal_light_time(2000)['signal_one_way_ms']
               -2*app.signal_light_time(1000)['signal_one_way_ms'])<0.02
    with pytest.raises(ValueError):
        app.signal_light_time(-1)

def test_track_carries_signal_light_time(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-95+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    current=result['current']
    assert current['signal_one_way_ms']>0
    assert abs(current['signal_round_trip_ms']-2*current['signal_one_way_ms'])<0.02
    assert current['signal_delay_verdict']
    assert result['passes']
    peak=result['passes'][0]['peak_signal']
    # At peak elevation the satellite is closest, so the pass delay
    # there matches the peak slant range it is reported beside.
    expected=app.signal_light_time(result['passes'][0]['peak_slant_range_km'])
    assert peak['signal_one_way_ms']==expected['signal_one_way_ms']

def test_orbital_velocity_and_specific_energy():
    import app, math, pytest
    # Synthetic check at ISS altitude near 420 km: circular orbit
    # speed about 7.66 km/s, kinetic energy about 29.35 MJ per kg,
    # and total specific energy the negative mirror of the kinetic.
    iss=app.orbital_velocity_energy(420)
    assert iss['orbital_velocity_km_s']==7.66
    assert iss['orbital_velocity_kmh']==27581
    assert iss['kinetic_energy_mj_per_kg']==29.35
    assert iss['potential_energy_mj_per_kg']==-58.7
    assert iss['specific_orbital_energy_mj_per_kg']==-29.35
    assert 'low orbit speed' in iss['orbital_energy_verdict']
    # Circular orbit identities: kinetic plus potential is the total,
    # kinetic is minus the total, potential is twice the total.
    for alt in (0,420,850,35786):
        e=app.orbital_velocity_energy(alt)
        assert abs(e['kinetic_energy_mj_per_kg']
                   +e['potential_energy_mj_per_kg']
                   -e['specific_orbital_energy_mj_per_kg'])<0.02
        assert abs(e['kinetic_energy_mj_per_kg']
                   +e['specific_orbital_energy_mj_per_kg'])<0.02
        # Speed squared over two is the kinetic energy per kg, with
        # km/s units giving megajoules per kg directly.
        assert abs(e['orbital_velocity_km_s']**2/2
                   -e['kinetic_energy_mj_per_kg'])<0.05
    # Higher is slower but closer to escaping: speed and kinetic
    # energy fall with altitude while total energy rises toward zero.
    geo=app.orbital_velocity_energy(35786)
    assert geo['orbital_velocity_km_s']==3.07
    assert geo['specific_orbital_energy_mj_per_kg']==-4.73
    assert geo['orbital_velocity_km_s']<iss['orbital_velocity_km_s']
    assert geo['specific_orbital_energy_mj_per_kg']>iss['specific_orbital_energy_mj_per_kg']
    assert 'small push per kilogram escapes' in geo['orbital_energy_verdict']
    # Even skimming the surface needs about 7.91 km/s. No circular
    # orbit around Earth is faster than that.
    assert app.orbital_velocity_energy(0)['orbital_velocity_km_s']==7.91
    assert app.orbital_velocity_energy(850)['orbital_velocity_km_s']==7.43
    with pytest.raises(ValueError):
        app.orbital_velocity_energy(-10)

def test_track_carries_orbital_velocity_energy(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    current=result['current']
    expected=app.orbital_velocity_energy(420)
    assert current['orbital_velocity_km_s']==expected['orbital_velocity_km_s']==7.66
    assert current['specific_orbital_energy_mj_per_kg']==-29.35
    assert current['kinetic_energy_mj_per_kg']==29.35
    # The circular estimate sits beside the SGP4 speed, close to it
    # for a near circular orbit but not pretending to be it.
    assert abs(current['orbital_velocity_kmh']-current['speed_kmh'])<100

def test_nodal_regression_iss_sample_tle():
    import app, pytest
    # Synthetic check on the sample ISS TLE (inclination 51.64 deg,
    # mean motion 15.49560532 rev per day): first order J2 nodal
    # regression is about minus 4.95 deg per day westward, so the
    # orbit plane makes a full rotation in about 72.7 days.
    r=app.nodal_regression_estimate(app.SAMPLE_TLE[1])
    assert r['nodal_regression_deg_per_day']==-4.95
    assert r['orbit_plane_direction']=='westward'
    assert r['orbit_plane_rotation_days']==72.7
    assert r['sun_sync_target_deg_per_day']==0.9856
    assert 'westward nodal regression' in r['nodal_regression_verdict']
    # Equatorial orbit regresses fastest, polar orbit plane is fixed,
    # and a retrograde orbit near 98.7 deg at weather satellite
    # altitude precesses east near the sun synchronous rate. These
    # lines are synthetic, built only to carry the columns read here.
    def line2(inc,ecc,mm):
        return f"2 00000 {inc:8.4f}   0.0000 {ecc:07.0f}   0.0000   0.0000 {mm:11.8f}    10"
    eq=app.nodal_regression_estimate(line2(0,0,15.51322767))
    assert eq['nodal_regression_deg_per_day']==-8.0
    polar=app.nodal_regression_estimate(line2(90,0,15.51322767))
    assert abs(polar['nodal_regression_deg_per_day'])<0.01
    assert polar['orbit_plane_rotation_days'] is None
    assert polar['orbit_plane_direction']=='nearly fixed'
    sunsync=app.nodal_regression_estimate(line2(98.7,0,14.14838094))
    assert sunsync['nodal_regression_deg_per_day']==0.98
    assert 'sun synchronous' in sunsync['nodal_regression_verdict']
    # Higher orbit, slower regression: cos and mean motion both shrink
    # the rate, so a geostationary style line barely moves.
    geo=app.nodal_regression_estimate(line2(0,0,1.00273791))
    assert abs(geo['nodal_regression_deg_per_day'])<0.02
    with pytest.raises(ValueError):
        app.nodal_regression_estimate('not a tle line')
    with pytest.raises(ValueError):
        app.nodal_regression_estimate(line2(200,0,15.0))

def test_track_carries_nodal_regression(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    current=result['current']
    expected=app.nodal_regression_estimate(app.SAMPLE_TLE[1])
    assert current['nodal_regression_deg_per_day']==expected['nodal_regression_deg_per_day']==-4.95
    assert current['orbit_plane_rotation_days']==72.7
    assert current['nodal_regression_verdict']

def test_orbit_shape_apogee_perigee_sample_tle():
    import app, pytest
    # Synthetic check on the sample ISS TLE (eccentricity 0.0006703,
    # mean motion 15.49560532 rev per day): semi major axis about
    # 6796.1 km, apogee about 422.6 km, perigee about 413.5 km. The
    # whole altitude swing is only about 9.1 km, which is why the
    # circular estimates elsewhere in the app work for the ISS.
    r=app.orbit_shape_estimate(app.SAMPLE_TLE[1])
    assert r['eccentricity']==0.00067
    assert r['semi_major_axis_km']==6796.1
    assert r['apogee_altitude_km']==422.6
    assert r['perigee_altitude_km']==413.5
    assert r['altitude_swing_km']==9.1
    assert 'near circular' in r['orbit_shape_verdict']
    # Synthetic lines carrying only the columns read here. A Molniya
    # style orbit (eccentricity 0.72, about 2 rev per day) dives to
    # roughly 1058 km and climbs to roughly 39300 km, a swing of
    # about 38242 km, nothing like the ISS.
    def line2(inc,ecc,mm):
        return f"2 00000 {inc:8.4f}   0.0000 {ecc:07.0f}   0.0000   0.0000 {mm:11.8f}    10"
    molniya=app.orbit_shape_estimate(line2(63.4,7200000,2.006))
    assert molniya['apogee_altitude_km']==39300.1
    assert molniya['perigee_altitude_km']==1057.9
    assert molniya['altitude_swing_km']==38242.3
    assert 'highly elliptical' in molniya['orbit_shape_verdict']
    # Geostationary style line: apogee and perigee both sit near
    # 35786 km with a swing under 2 km.
    geo=app.orbit_shape_estimate(line2(0,200,1.00273791))
    assert abs(geo['apogee_altitude_km']-35786)<2
    assert geo['altitude_swing_km']<2
    # Zero eccentricity means apogee equals perigee exactly.
    circ=app.orbit_shape_estimate(line2(51.6,0,15.49560532))
    assert circ['apogee_altitude_km']==circ['perigee_altitude_km']
    assert circ['altitude_swing_km']==0
    # Middle bands get their own verdicts.
    assert 'mildly elliptical' in app.orbit_shape_estimate(line2(50,500000,14.0))['orbit_shape_verdict']
    assert app.orbit_shape_estimate(line2(50,2000000,10.0))['orbit_shape_verdict'].startswith('elliptical')
    with pytest.raises(ValueError):
        app.orbit_shape_estimate('not a tle line')
    with pytest.raises(ValueError):
        app.orbit_shape_estimate(line2(50,0,0))

def test_track_carries_orbit_shape(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    current=result['current']
    expected=app.orbit_shape_estimate(app.SAMPLE_TLE[1])
    assert current['apogee_altitude_km']==expected['apogee_altitude_km']==422.6
    assert current['perigee_altitude_km']==413.5
    assert current['altitude_swing_km']==9.1
    assert 'near circular' in current['orbit_shape_verdict']

def test_orbit_phase_sample_tle_at_epoch():
    import app
    from datetime import datetime, timezone, timedelta
    # Synthetic check at the sample TLE epoch itself, 2024 day 1.5,
    # which is Jan 1 at 12:00 UTC. Mean anomaly there is the 25.2906
    # degrees printed in the TLE, and with eccentricity near zero the
    # true anomaly matches it. Period from mean motion is about
    # 92.9 minutes, so it is about 6.5 minutes past perigee, with
    # apogee in about 39.9 minutes and the next perigee in 86.4.
    epoch=datetime(2024,1,1,12,tzinfo=timezone.utc)
    r=app.orbit_phase_estimate(*app.SAMPLE_TLE,epoch)
    assert r['tle_age_days']==0.0
    assert r['mean_anomaly_deg']==25.3
    assert r['true_anomaly_deg']==25.3
    assert r['argument_of_perigee_deg']==70.0
    assert r['minutes_since_perigee']==6.5
    assert r['minutes_to_next_apogee']==39.9
    assert r['minutes_to_next_perigee']==86.4
    assert 'near circular' in r['orbit_phase_verdict']
    # Thirty minutes later the mean anomaly clock has advanced by
    # 360 degrees times 15.4956 rev per day times half an hour, about
    # 116 degrees, putting apogee about 9.9 minutes away. That steady
    # clock rate is the whole propagation model, labeled as such.
    later=app.orbit_phase_estimate(*app.SAMPLE_TLE,epoch+timedelta(minutes=30))
    assert later['mean_anomaly_deg']==141.5
    assert later['minutes_to_next_apogee']==9.9
    assert later['tle_age_days']==0.02
    # One full day later it has done 15 full orbits plus a fraction,
    # so the phase is 25.3 plus 0.4956 of a turn, about 203.7 degrees.
    day=app.orbit_phase_estimate(*app.SAMPLE_TLE,epoch+timedelta(days=1))
    assert day['mean_anomaly_deg']==203.7
    assert day['tle_age_days']==1.0
    # Since perigee plus to next perigee is always one period.
    assert abs(r['minutes_since_perigee']
               +r['minutes_to_next_perigee']-92.9)<0.2

def test_orbit_phase_molniya_true_anomaly_races_near_perigee():
    import app, pytest
    from datetime import datetime, timezone
    # Synthetic lines carrying only the columns read here. A Molniya
    # style orbit, eccentricity 0.72 and about 2 rev per day, period
    # about 717.8 minutes. Mean anomaly is a steady clock, but true
    # anomaly is the real angle from perigee, and Kepler equation
    # makes it race near perigee and crawl near apogee.
    def line1(yy,day):
        return f"1 00000U 98067A   {yy:02d}{day:012.8f}  .00016717  00000-0  10270-3 0  9000"
    def line2(ecc,argp,ma,mm):
        return f"2 00000  63.4000   0.0000 {ecc:07.0f} {argp:8.4f} {ma:8.4f} {mm:11.8f}    10"
    at_epoch=datetime(2024,1,1,tzinfo=timezone.utc)
    perigee=app.orbit_phase_estimate(line1(24,1.0),line2(7200000,270,0,2.006),at_epoch)
    assert perigee['true_anomaly_deg']==0.0
    assert perigee['minutes_since_perigee']==0.0
    # At the exact event, the next perigee is a full period away.
    assert perigee['minutes_to_next_perigee']==717.8
    assert perigee['minutes_to_next_apogee']==358.9
    assert 'near perigee' in perigee['orbit_phase_verdict']
    # Only 10 degrees of mean anomaly, about 19.9 minutes of clock,
    # and the real angle from perigee is already about 70.2 degrees.
    # That angular sprint is why perigee passes are so brief.
    sprint=app.orbit_phase_estimate(line1(24,1.0),line2(7200000,270,10,2.006),at_epoch)
    assert sprint['minutes_since_perigee']==19.9
    assert sprint['true_anomaly_deg']==70.2
    # Half a period of clock reaches apogee exactly, and the verdict
    # flips to the slow end of the orbit.
    apogee=app.orbit_phase_estimate(line1(24,1.0),line2(7200000,270,180,2.006),at_epoch)
    assert apogee['true_anomaly_deg']==180.0
    assert apogee['minutes_to_next_perigee']==358.9
    assert 'near apogee' in apogee['orbit_phase_verdict']
    # Three quarters around the clock, true anomaly lags at about
    # 204.1 degrees: most of the remaining angle is covered in the
    # fast dive to perigee.
    falling=app.orbit_phase_estimate(line1(24,1.0),line2(7200000,270,270,2.006),at_epoch)
    assert falling['true_anomaly_deg']==204.1
    assert 'falling toward perigee' in falling['orbit_phase_verdict']
    climbing=app.orbit_phase_estimate(line1(24,1.0),line2(7200000,270,90,2.006),at_epoch)
    assert climbing['true_anomaly_deg']==155.9
    assert 'climbing toward apogee' in climbing['orbit_phase_verdict']
    # Two digit epoch year pivot: 99 is 1999, not 2099.
    old=app.orbit_phase_estimate(line1(99,1.0),line2(0,0,0,15.0),
                                 datetime(1999,1,1,tzinfo=timezone.utc))
    assert old['tle_age_days']==0.0
    assert old['minutes_to_next_apogee']==48.0
    with pytest.raises(ValueError):
        app.orbit_phase_estimate('not a tle','also not',at_epoch)
    with pytest.raises(ValueError):
        app.orbit_phase_estimate(line1(24,400.0),line2(0,0,0,15.0),at_epoch)

def test_track_carries_orbit_phase(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    current=result['current']
    # The sample TLE is from 2024, so its age at run time is honestly
    # large, and the phase is a propagated estimate, not a fresh fix.
    assert current['tle_age_days']>365
    assert 0<=current['mean_anomaly_deg']<360
    assert 0<=current['true_anomaly_deg']<360
    assert current['argument_of_perigee_deg']==70.0
    assert current['minutes_since_perigee']>=0
    assert current['minutes_to_next_apogee']>0
    assert current['minutes_to_next_perigee']>0
    assert 'near circular' in current['orbit_phase_verdict']

def test_apsidal_precession_sample_tle():
    import app
    r=app.apsidal_precession_estimate(app.SAMPLE_TLE[1])
    # Synthetic check on the sample ISS TLE, inclination 51.64
    # degrees: perigee advances about 3.69 degrees per day inside
    # the orbit plane, a full rotation in about 97.5 days, slower
    # than the plane itself regresses. Near circular, so the
    # verdict admits perigee is barely a place here.
    assert r['apsidal_precession_deg_per_day']==3.69
    assert r['perigee_drift_direction']=='advancing'
    assert r['perigee_full_rotation_days']==97.5
    assert r['critical_inclination_deg']==63.4
    assert 'near circular' in r['apsidal_precession_verdict']

def test_apsidal_precession_critical_inclination_freezes_perigee():
    import app, pytest
    # Synthetic lines carrying only the columns read here.
    def line2(inc,ecc,mm):
        return f"2 00000 {inc:8.4f}   0.0000 {ecc:07.0f} {270:8.4f} {0:8.4f} {mm:11.8f}    10"
    # Molniya style orbit at the critical inclination: the factor
    # 5 cos squared inclination minus 1 crosses zero near 63.4
    # degrees, so perigee stays frozen and apogee stays parked.
    molniya=app.apsidal_precession_estimate(line2(63.4,7200000,2.006))
    assert molniya['apsidal_precession_deg_per_day']==0.0
    assert molniya['perigee_drift_direction']=='nearly frozen'
    assert molniya['perigee_full_rotation_days'] is None
    assert 'critical' in molniya['apsidal_precession_verdict']
    # Equatorial low orbit twists fastest, about 15.97 degrees per
    # day, a full perigee rotation in about 22.5 days.
    equatorial=app.apsidal_precession_estimate(line2(0,1000,15.5))
    assert equatorial['apsidal_precession_deg_per_day']==15.97
    assert equatorial['perigee_full_rotation_days']==22.5
    # Past the critical inclination the sign flips: a polar orbit
    # perigee retreats about 3.42 degrees per day.
    polar=app.apsidal_precession_estimate(line2(90,1000,14.5))
    assert polar['apsidal_precession_deg_per_day']==-3.42
    assert polar['perigee_drift_direction']=='retreating'
    assert polar['perigee_full_rotation_days']==105.4
    with pytest.raises(ValueError):
        app.apsidal_precession_estimate('not a tle')
    with pytest.raises(ValueError):
        app.apsidal_precession_estimate(line2(200,1000,15.0))

def test_track_carries_apsidal_precession(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    assert current['apsidal_precession_deg_per_day']==3.69
    assert current['perigee_drift_direction']=='advancing'
    assert current['perigee_full_rotation_days']==97.5

def test_drag_decay_sample_iss_tle():
    import app
    # Reference check: the sample ISS TLE prints the mean motion
    # derivative divided by 2 as 0.00016717 rev per day squared, so
    # mean motion rises by 0.00033434 rev per day each day. Kepler
    # third law, da/dt equals minus two thirds a over n times dn/dt
    # with a about 6796 km and n 15.4956 rev per day, gives about
    # 97.8 m of altitude lost per day. That matches the roughly
    # 100 m per day the ISS is reported to lose near solar maximum,
    # about 2 to 3 km per month, which is why it needs reboosts.
    r=app.drag_decay_estimate(*app.SAMPLE_TLE)
    assert r['mean_motion_increase_rev_per_day_per_day']==0.00033434
    assert r['altitude_loss_m_per_day']==97.8
    assert r['altitude_loss_km_per_month']==2.98
    assert r['period_shortening_s_per_day']==0.1203
    assert r['assumed_scale_height_km']==55
    # Exponential atmosphere timescale, scale height over decay rate:
    # 55 km over about 0.098 km per day is roughly 1.54 years, the
    # right order for an unreboosted ISS near solar maximum. It is a
    # timescale, not a reentry date, and the verdict says years.
    assert r['rough_lifetime_years']==1.54
    assert 'without reboost' in r['drag_decay_verdict']

def test_drag_decay_altitude_bands_and_no_signal():
    import app, pytest
    # Synthetic lines carrying only the columns read here.
    def line1(ndot_half):
        return f"1 00000U 98067A   24001.50000000 {ndot_half:10.8f}  00000-0  10270-3 0  9000"
    def line2(mm):
        return f"2 00000  51.6400   0.0000 0006703   0.0000   0.0000 {mm:11.8f}    10"
    # Weather satellite altitude near 850 km with a tiny derivative:
    # under a metre a day lost and a centuries scale lifetime, so
    # drag is not what ends that orbit.
    high=app.drag_decay_estimate(line1(0.000001),line2(14.12))
    assert high['altitude_loss_m_per_day']==0.7
    assert high['assumed_scale_height_km']==80
    assert high['rough_lifetime_years']==320.79
    assert 'centuries' in high['drag_decay_verdict']
    # Low near 300 km with a large derivative: over half a km a day
    # lost and a months scale lifetime. Lower always decays faster
    # for a comparable derivative, the runaway at the end of life.
    low=app.drag_decay_estimate(line1(0.001),line2(15.9))
    assert low['altitude_loss_m_per_day']==560.2
    assert low['rough_lifetime_years']==0.22
    assert 'months' in low['drag_decay_verdict']
    assert low['altitude_loss_m_per_day']>high['altitude_loss_m_per_day']
    # Zero or negative derivative is readable but carries no drag
    # signal, so it reports unavailable fields, never a fake lifetime.
    for ndot_half in (0.0,-0.00001):
        none=app.drag_decay_estimate(line1(ndot_half),line2(15.49560532))
        assert none['altitude_loss_m_per_day'] is None
        assert none['rough_lifetime_years'] is None
        assert 'unavailable' in none['drag_decay_verdict']
    with pytest.raises(ValueError):
        app.drag_decay_estimate('not a tle','also not')
    with pytest.raises(ValueError):
        app.drag_decay_estimate(line1(0.0001),line2(0))

def test_track_carries_drag_decay(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    expected=app.drag_decay_estimate(*app.SAMPLE_TLE)
    assert current['altitude_loss_m_per_day']==expected['altitude_loss_m_per_day']==97.8
    assert current['rough_lifetime_years']==1.54
    assert current['drag_decay_verdict']

def test_vis_viva_speed_sample_iss_tle():
    import app
    # Reference check: sample ISS TLE eccentricity 0.0006703 and mean
    # motion 15.49560532 rev per day give semi major axis about
    # 6796.1 km. Vis viva, sqrt(mu(2/r - 1/a)), gives about
    # 7.664 km/s at perigee radius and 7.653 km/s at apogee radius,
    # bracketing the known ISS speed near 7.66 km/s. The swing is
    # only about 10.3 m/s, matching the near circular shape.
    r=app.vis_viva_speed_estimate(app.SAMPLE_TLE[1])
    assert r['perigee_speed_km_s']==7.664
    assert r['apogee_speed_km_s']==7.653
    assert r['perigee_speed_kmh']==27589
    assert r['apogee_speed_kmh']==27552
    assert r['speed_swing_m_per_s']==10.3
    assert r['perigee_to_apogee_speed_ratio']==1.001
    assert 'near circular' in r['vis_viva_speed_verdict']

def test_vis_viva_speed_molniya_and_circular():
    import app, pytest
    def line2(ecc,mm):
        return f"2 00000  63.4000   0.0000 {ecc:07.0f} {270:8.4f} {0:8.4f} {mm:11.8f}    10"
    # Molniya style orbit, eccentricity 0.72, mean motion 2.006 rev
    # per day: published Molniya speeds are roughly 9.6 km/s at
    # perigee and 1.6 km/s at apogee, and vis viva on these elements
    # gives 9.602 and 1.563. Ratio must also equal (1+e)/(1-e) by
    # angular momentum conservation: 1.72/0.28 is about 6.143.
    molniya=app.vis_viva_speed_estimate(line2(7200000,2.006))
    assert molniya['perigee_speed_km_s']==9.602
    assert molniya['apogee_speed_km_s']==1.563
    assert molniya['speed_swing_m_per_s']==8038.9
    assert molniya['perigee_to_apogee_speed_ratio']==6.143
    assert abs(molniya['perigee_to_apogee_speed_ratio']-1.72/0.28)<0.001
    assert 'sprints through perigee' in molniya['vis_viva_speed_verdict']
    # Exactly circular elements: perigee and apogee speeds collapse
    # to the circular speed at that semi major axis, swing zero.
    circular=app.vis_viva_speed_estimate(line2(0,15.49560532))
    assert circular['perigee_speed_km_s']==circular['apogee_speed_km_s']==7.658
    assert circular['speed_swing_m_per_s']==0.0
    assert circular['perigee_to_apogee_speed_ratio']==1.0
    with pytest.raises(ValueError):
        app.vis_viva_speed_estimate('not a tle')
    with pytest.raises(ValueError):
        app.vis_viva_speed_estimate(line2(1000,0))

def test_track_carries_vis_viva_speed(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    assert current['perigee_speed_km_s']==7.664
    assert current['apogee_speed_km_s']==7.653
    assert current['speed_swing_m_per_s']==10.3
    assert current['vis_viva_speed_verdict']

def test_angular_momentum_sample_iss_tle():
    import app
    # Reference check: sample ISS TLE eccentricity 0.0006703 and mean
    # motion 15.49560532 rev per day give semi major axis about
    # 6796.1 km. Specific angular momentum h equals sqrt(mu a
    # (1 minus e squared)), about 52047.5 km2/s, close to radius
    # times speed, about 6796 km times 7.66 km/s. Areal velocity is
    # h over 2, about 26023.8 km2/s by Kepler second law.
    r=app.angular_momentum_estimate(app.SAMPLE_TLE[1])
    assert r['specific_angular_momentum_km2_s']==52047.5
    assert r['areal_velocity_km2_s']==26023.8
    assert r['semi_latus_rectum_km']==6796.1
    assert r['orbit_ellipse_area_million_km2']==145.1
    assert 'near circular' in r['angular_momentum_verdict']
    # Areal velocity times the period in seconds must recover the
    # ellipse area, because the Earth to satellite line sweeps the
    # whole ellipse once per orbit at that constant rate.
    period_s=86400/15.49560532
    swept=r['areal_velocity_km2_s']*period_s/1e6
    assert abs(swept-r['orbit_ellipse_area_million_km2'])<0.1

def test_angular_momentum_molniya_circular_and_geo():
    import app, pytest
    def line2(ecc,mm):
        return f"2 00000  63.4000   0.0000 {ecc:07.0f} {270:8.4f} {0:8.4f} {mm:11.8f}    10"
    # Molniya style orbit, eccentricity 0.72, mean motion 2.006 rev
    # per day: h is about 71400.7 km2/s, larger than the ISS value
    # even though apogee speed is far slower, because the orbit is
    # so much bigger. Cross check with vis viva: perigee radius
    # times perigee speed and apogee radius times apogee speed both
    # equal h, which is angular momentum conservation.
    molniya=app.angular_momentum_estimate(line2(7200000,2.006))
    assert molniya['specific_angular_momentum_km2_s']==71400.7
    assert molniya['areal_velocity_km2_s']==35700.4
    assert molniya['semi_latus_rectum_km']==12789.9
    assert molniya['orbit_ellipse_area_million_km2']==1537.6
    assert 'Kepler second law' in molniya['angular_momentum_verdict']
    shape=app.orbit_shape_estimate(line2(7200000,2.006))
    speeds=app.vis_viva_speed_estimate(line2(7200000,2.006))
    perigee_radius=shape['perigee_altitude_km']+6378.137
    apogee_radius=shape['apogee_altitude_km']+6378.137
    assert abs(perigee_radius*speeds['perigee_speed_km_s']
               -molniya['specific_angular_momentum_km2_s'])<10
    assert abs(apogee_radius*speeds['apogee_speed_km_s']
               -molniya['specific_angular_momentum_km2_s'])<10
    # Exactly circular elements at ISS mean motion: h is radius
    # times circular speed, 6796.1 km times about 7.658 km/s.
    circular=app.angular_momentum_estimate(line2(0,15.49560532))
    assert circular['specific_angular_momentum_km2_s']==52047.6
    assert circular['areal_velocity_km2_s']==26023.8
    # Geostationary style line: much larger orbit, much larger h,
    # about 129640.5 km2/s, despite the slower 3.07 km/s speed.
    geo=app.angular_momentum_estimate(line2(200,1.00273791))
    assert geo['specific_angular_momentum_km2_s']==129640.5
    assert geo['areal_velocity_km2_s']==64820.2
    assert geo['orbit_ellipse_area_million_km2']==5585.2
    with pytest.raises(ValueError):
        app.angular_momentum_estimate('not a tle')
    with pytest.raises(ValueError):
        app.angular_momentum_estimate(line2(1000,0))

def test_track_carries_angular_momentum(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    assert current['specific_angular_momentum_km2_s']==52047.5
    assert current['areal_velocity_km2_s']==26023.8
    assert current['semi_latus_rectum_km']==6796.1
    assert current['angular_momentum_verdict']

def test_ground_track_longitude_shift_sample_iss_tle():
    import app
    # Synthetic check on the sample ISS TLE, mean motion 15.49560532
    # rev per day. Period is 1440 divided by that, about 92.93 min.
    # Earth rotation shift per orbit is minus 360 times period over
    # the 1436.068 min sidereal day, about minus 23.296 degrees.
    # Nodal regression of minus 4.95 degrees per day spread over
    # 15.4956 orbits adds about minus 0.319 degrees per orbit.
    r=app.ground_track_longitude_shift_estimate(app.SAMPLE_TLE[1])
    assert r['mean_motion_rev_per_day']==15.49561
    assert r['tle_orbital_period_min']==92.93
    assert r['sidereal_day_min']==1436.068
    assert r['earth_rotation_shift_deg_per_orbit']==-23.296
    assert r['nodal_shift_deg_per_orbit']==-0.319
    assert r['total_ground_track_shift_deg_per_orbit']==-23.615
    # Hand check of the sidereal identity: Earth rotation shift per
    # orbit times revolutions per day is one sidereal rotation in a
    # solar day, about minus 360.986 degrees, before the nodal term.
    assert abs(r['earth_rotation_shift_deg_per_orbit']
               *15.49560532+360.986)<0.05
    # After one day the unwrapped total is about minus 365.94
    # degrees, and with the integer rotation removed the remainder
    # is about minus 5.94 degrees: minus 0.986 from the extra
    # sidereal rotation plus minus 4.95 of nodal regression.
    assert r['ground_track_shift_deg_per_day_unwrapped']==-365.94
    assert r['ground_track_shift_deg_per_day_wrapped']==-5.94
    assert abs(r['ground_track_shift_deg_per_day_wrapped']
               -(-0.986-4.95))<0.01
    assert 'west of the previous one' in r['ground_track_shift_verdict']

def test_ground_track_longitude_shift_sun_sync_geo_and_bad_tle():
    import app, pytest
    # Synthetic lines carrying only the columns read here and by the
    # nodal regression estimate it builds on.
    def line2(inc,ecc,mm):
        return f"2 00000 {inc:8.4f}   0.0000 {ecc:07.0f}   0.0000   0.0000 {mm:11.8f}    10"
    # Sun synchronous style orbit, inclination 98.7 degrees and mean
    # motion 14.14838094 rev per day: each orbit still shifts about
    # 25.445 degrees west, but nodal precession near plus 0.98
    # degrees per day cancels the extra sidereal rotation, so the
    # wrapped daily remainder is near zero and the pattern repeats.
    sunsync=app.ground_track_longitude_shift_estimate(line2(98.7,0,14.14838094))
    assert sunsync['tle_orbital_period_min']==101.78
    assert sunsync['earth_rotation_shift_deg_per_orbit']==-25.514
    assert sunsync['nodal_shift_deg_per_orbit']==0.069
    assert sunsync['total_ground_track_shift_deg_per_orbit']==-25.445
    assert abs(sunsync['ground_track_shift_deg_per_day_wrapped'])<0.1
    assert 'nearly repeats' in sunsync['ground_track_shift_verdict']
    # Geostationary style line: period is one sidereal day, so the
    # Earth rotation shift is a full minus 360 degrees per orbit
    # and the satellite hangs over nearly one longitude.
    geo=app.ground_track_longitude_shift_estimate(line2(0,0,1.00273791))
    assert geo['tle_orbital_period_min']==1436.07
    assert geo['earth_rotation_shift_deg_per_orbit']==-360.0
    assert abs(geo['total_ground_track_shift_deg_per_orbit']+360)<0.02
    assert 'nearly fixed longitude' in geo['ground_track_shift_verdict']
    # Polar orbit has no nodal term, so total equals Earth rotation
    # shift alone, the cleanest check that the terms add correctly.
    polar=app.ground_track_longitude_shift_estimate(line2(90,0,15.51322767))
    assert polar['nodal_shift_deg_per_orbit']==0.0
    assert polar['total_ground_track_shift_deg_per_orbit']==polar['earth_rotation_shift_deg_per_orbit']
    # Unreadable TLE raises the same way sibling estimates do, so
    # track() can report unavailable instead of a fake shift.
    with pytest.raises(ValueError):
        app.ground_track_longitude_shift_estimate('not a tle')
    with pytest.raises(ValueError):
        app.ground_track_longitude_shift_estimate(line2(51.6,0,0))

def test_track_carries_ground_track_longitude_shift(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    expected=app.ground_track_longitude_shift_estimate(app.SAMPLE_TLE[1])
    assert current['tle_orbital_period_min']==expected['tle_orbital_period_min']==92.93
    assert current['earth_rotation_shift_deg_per_orbit']==-23.296
    assert current['total_ground_track_shift_deg_per_orbit']==-23.615
    assert current['ground_track_shift_deg_per_day_wrapped']==-5.94
    assert current['ground_track_shift_verdict']
    # The older altitude based shift stays a positive magnitude and
    # is not overwritten by the signed TLE estimate.
    assert current['ground_track_shift_deg_per_orbit']>20
    # Unreadable TLE fields report unavailable with null values, the
    # same honesty pattern as the sibling estimates in track().
    def unreadable(line2): raise ValueError('unreadable')
    monkeypatch.setattr(app,'ground_track_longitude_shift_estimate',unreadable)
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    assert current['total_ground_track_shift_deg_per_orbit'] is None
    assert current['earth_rotation_shift_deg_per_orbit'] is None
    assert 'unavailable' in current['ground_track_shift_verdict']

def test_sun_synchronous_inclination_sample_iss_tle():
    import app
    # Synthetic check on the sample ISS TLE: inclination 51.64
    # degrees, eccentricity 0.0006703, mean motion 15.49560532 rev
    # per day, semi major axis about 6796.1 km. The J2 coefficient
    # 1.5 J2 (Re over p) squared times mean motion is about 7.9789
    # degrees per day, so the actual nodal rate is minus that times
    # cos(51.64 degrees), about minus 4.9517 degrees per day, nowhere
    # near the sun synchronous target of plus 0.985647 degrees per
    # day. Solving minus target over coefficient for the cosine gives
    # a required inclination near 97.10 degrees at this altitude,
    # about 45.46 degrees more retrograde than the station flies.
    r=app.sun_synchronous_inclination_estimate(app.SAMPLE_TLE[1])
    assert r['actual_inclination_deg']==51.64
    assert r['required_sun_sync_inclination_deg']==97.1
    assert r['sun_sync_inclination_difference_deg']==-45.46
    assert r['sun_sync_actual_nodal_rate_deg_per_day']==-4.9517
    assert r['sun_sync_required_nodal_rate_deg_per_day']==0.985647
    assert r['is_near_sun_synchronous'] is False
    assert 'not sun synchronous' in r['sun_sync_verdict']

def test_sun_synchronous_inclination_700km_impossible_and_bad_tle():
    import app, math, pytest
    def line2(inc,ecc,mm):
        return f"2 00000 {inc:8.4f}   0.0000 {ecc:07.0f}   0.0000   0.0000 {mm:11.8f}    10"
    # Circular orbit near 700 km altitude: semi major axis about
    # 7078.137 km means mean motion about 14.57888518 rev per day by
    # Kepler third law. Known sun synchronous design point there is
    # inclination about 98.2 degrees, so a line at exactly 98.2
    # degrees should come back near sun synchronous, with required
    # inclination inside 97.5 to 98.8 degrees.
    r=app.sun_synchronous_inclination_estimate(line2(98.2,0,14.57888518))
    assert r['actual_inclination_deg']==98.2
    assert 97.5<=r['required_sun_sync_inclination_deg']<=98.8
    assert r['required_sun_sync_inclination_deg']==98.19
    assert r['sun_sync_inclination_difference_deg']==0.01
    assert r['sun_sync_actual_nodal_rate_deg_per_day']==0.9871
    assert r['is_near_sun_synchronous'] is True
    assert 'near sun synchronous' in r['sun_sync_verdict']
    # Independent plug back check, computed here from the formula
    # rather than through the app: feeding the required inclination
    # into minus 1.5 J2 (Re over p) squared n cos(i) must return the
    # sun synchronous rate, 360 over 365.2422 degrees per day.
    mu=398600.4418; j2=1.08262668e-3; re=6378.137
    n_rad_s=14.57888518*2*math.pi/86400
    semi_major_km=(mu/n_rad_s**2)**(1/3)
    assert abs(semi_major_km-re-700)<1
    rate=math.degrees(-1.5*j2*(re/semi_major_km)**2*n_rad_s
                      *math.cos(math.radians(
                          r['required_sun_sync_inclination_deg'])))*86400
    assert abs(rate-360/365.2422)<0.001
    # GPS altitude style line, mean motion 2.005 rev per day: the J2
    # coefficient is only about 0.0676 degrees per day, far below
    # the 0.985647 target, so the solved cosine is about minus 14.6,
    # outside minus 1 to 1, and no inclination can be sun
    # synchronous there. Geostationary altitude is weaker still.
    gps=app.sun_synchronous_inclination_estimate(line2(55,0,2.005))
    assert gps['required_sun_sync_inclination_deg'] is None
    assert gps['sun_sync_inclination_difference_deg'] is None
    assert gps['is_near_sun_synchronous'] is False
    assert 'impossible at this altitude' in gps['sun_sync_verdict']
    geo=app.sun_synchronous_inclination_estimate(line2(0,0,1.00273791))
    assert geo['required_sun_sync_inclination_deg'] is None
    assert 'impossible at this altitude' in geo['sun_sync_verdict']
    # Unreadable TLE raises the same way sibling estimates do, so
    # track() can report unavailable instead of a fake inclination.
    with pytest.raises(ValueError):
        app.sun_synchronous_inclination_estimate('not a tle')
    with pytest.raises(ValueError):
        app.sun_synchronous_inclination_estimate(line2(51.6,0,0))

def test_track_carries_sun_synchronous_inclination(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    expected=app.sun_synchronous_inclination_estimate(app.SAMPLE_TLE[1])
    assert current['actual_inclination_deg']==expected['actual_inclination_deg']==51.64
    assert current['required_sun_sync_inclination_deg']==97.1
    assert current['sun_sync_inclination_difference_deg']==-45.46
    assert current['sun_sync_actual_nodal_rate_deg_per_day']==-4.9517
    assert current['sun_sync_required_nodal_rate_deg_per_day']==0.985647
    assert current['is_near_sun_synchronous'] is False
    assert 'not sun synchronous' in current['sun_sync_verdict']
    # The older nodal regression fields stay in place beside it.
    assert current['nodal_regression_deg_per_day']==-4.95
    # Unreadable TLE fields report unavailable with null values, the
    # same honesty pattern as the sibling estimates in track().
    def unreadable(line2): raise ValueError('unreadable')
    monkeypatch.setattr(app,'sun_synchronous_inclination_estimate',unreadable)
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    assert current['actual_inclination_deg'] is None
    assert current['required_sun_sync_inclination_deg'] is None
    assert current['sun_sync_actual_nodal_rate_deg_per_day'] is None
    assert 'unavailable' in current['sun_sync_verdict']

def test_repeat_ground_track_sample_iss_tle():
    import app
    # Synthetic check on the sample ISS TLE, mean motion 15.49560532
    # rev per solar day and nodal regression minus 4.95 degrees per
    # day. Earth rotates 360.985647 degrees per solar day, so the
    # rotation relative to the node is 365.935647 degrees per day
    # and the effective rate is 15.49560532 times 360 over
    # 365.935647, about 15.24426 orbits per nodal day. The nearest
    # small integer ratio is 61 orbits in 4 nodal days, 15.25 per
    # day, and the residual is 360 times (4 minus 61 over 15.24426),
    # about minus 0.542 degrees per cycle, inside the stated 1.0
    # degree near repeat tolerance. Those 61 orbits take 61 over
    # 15.49561, about 3.937 solar days, not 4 solar days, because a
    # nodal day here is an Earth rotation relative to the node.
    r=app.repeat_ground_track_estimate(app.SAMPLE_TLE[1])
    assert r['repeat_orbits_per_day']==15.49561
    assert r['repeat_effective_orbits_per_day']==15.24426
    assert r['repeat_nodal_regression_deg_per_day']==-4.95
    assert r['repeat_orbits']==61
    assert r['repeat_cycle_days']==4
    assert r['repeat_cycle_solar_days']==3.937
    assert r['repeat_ratio_orbits_per_day']==15.25
    assert r['repeat_residual_longitude_shift_deg_per_cycle']==-0.542
    assert r['repeat_residual_longitude_shift_deg_per_day']==-0.136
    assert r['repeat_tolerance_deg']==1.0
    assert r['repeat_search_max_cycle_days']==30
    assert r['is_near_repeat_ground_track'] is True
    assert 'near repeat' in r['repeat_ground_track_verdict']
    # Independent search, computed here rather than through the app:
    # no cycle of 1 to 30 nodal days beats 61 orbits in 4.
    effective=15.49560532*360/(360.98564736+4.95)
    for days in range(1,31):
        orbits=max(1,round(effective*days))
        residual=abs(360*(days-orbits/effective))
        assert residual>=abs(r['repeat_residual_longitude_shift_deg_per_cycle'])-0.001

def test_repeat_ground_track_exact_resonance_and_geo():
    import app
    def line2(inc,ecc,mm):
        return f"2 00000 {inc:8.4f}   0.0000 {ecc:07.0f}   0.0000   0.0000 {mm:11.8f}    10"
    # Exact synthetic resonance: a polar orbit has no nodal
    # regression, so an effective rate of exactly 15.0 orbits per
    # nodal day needs mean motion 15 times 360.98564736 over 360,
    # which is 15.04106864 rev per solar day. Then 15 orbits in 1
    # nodal day leaves zero residual, and the tie with 30 orbits
    # in 2 days goes to the shortest cycle.
    exact=app.repeat_ground_track_estimate(line2(90,0,15.04106864))
    assert exact['repeat_orbits_per_day']==15.04107
    assert exact['repeat_effective_orbits_per_day']==15.0
    assert exact['repeat_nodal_regression_deg_per_day']==0.0
    assert exact['repeat_orbits']==15
    assert exact['repeat_cycle_days']==1
    assert exact['repeat_cycle_solar_days']==0.997
    assert exact['repeat_residual_longitude_shift_deg_per_cycle']==0.0
    assert exact['is_near_repeat_ground_track'] is True
    # Geostationary style line: mean motion 1.00273791 rev per
    # solar day looks like more than one orbit a day, but adjusted
    # for Earth rotation and the small nodal term the effective
    # rate is 1.00273791 times 360 over 360.995647, about 0.99997
    # orbits per nodal day. Best ratio is 1 orbit in 1 nodal day
    # with residual 360 times (1 minus 1 over 0.99997), about
    # minus 0.010 degrees per cycle, which is the fixed longitude.
    geo=app.repeat_ground_track_estimate(line2(0,0,1.00273791))
    assert geo['repeat_orbits_per_day']==1.00274
    assert geo['repeat_effective_orbits_per_day']==0.99997
    assert geo['repeat_orbits']==1
    assert geo['repeat_cycle_days']==1
    assert geo['repeat_residual_longitude_shift_deg_per_cycle']==-0.01
    assert geo['is_near_repeat_ground_track'] is True

def test_repeat_ground_track_not_near_and_bad_tle():
    import app, pytest
    def line2(inc,ecc,mm):
        return f"2 00000 {inc:8.4f}   0.0000 {ecc:07.0f}   0.0000   0.0000 {mm:11.8f}    10"
    # Polar line at exactly 2.5 rev per solar day: effective rate
    # is 2.5 times 360 over 360.985647, about 2.49317 orbits per
    # nodal day. The best ratio inside 30 nodal days is 5 orbits
    # in 2 days, but the residual is minus twice 0.985647, about
    # minus 1.971 degrees per cycle, outside the 1.0 degree
    # tolerance, so the verdict must say not a near repeat instead
    # of dressing the best available ratio up as a resonance.
    r=app.repeat_ground_track_estimate(line2(90,0,2.5))
    assert r['repeat_effective_orbits_per_day']==2.49317
    assert r['repeat_orbits']==5
    assert r['repeat_cycle_days']==2
    assert r['repeat_residual_longitude_shift_deg_per_cycle']==-1.971
    assert r['is_near_repeat_ground_track'] is False
    assert 'not a near repeat' in r['repeat_ground_track_verdict']
    # Unreadable TLE raises the same way sibling estimates do, so
    # track() can report unavailable instead of a fake ratio.
    with pytest.raises(ValueError):
        app.repeat_ground_track_estimate('not a tle')
    with pytest.raises(ValueError):
        app.repeat_ground_track_estimate(line2(51.6,0,0))

def test_track_carries_repeat_ground_track(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    expected=app.repeat_ground_track_estimate(app.SAMPLE_TLE[1])
    assert current['repeat_orbits']==expected['repeat_orbits']==61
    assert current['repeat_cycle_days']==4
    assert current['repeat_effective_orbits_per_day']==15.24426
    assert current['repeat_residual_longitude_shift_deg_per_cycle']==-0.542
    assert current['is_near_repeat_ground_track'] is True
    assert 'near repeat' in current['repeat_ground_track_verdict']
    # The older ground track shift fields stay in place beside it.
    assert current['total_ground_track_shift_deg_per_orbit']==-23.615
    # Unreadable TLE fields report unavailable with null values, the
    # same honesty pattern as the sibling estimates in track().
    def unreadable(line2): raise ValueError('unreadable')
    monkeypatch.setattr(app,'repeat_ground_track_estimate',unreadable)
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    assert current['repeat_orbits'] is None
    assert current['repeat_cycle_days'] is None
    assert current['repeat_residual_longitude_shift_deg_per_cycle'] is None
    assert current['is_near_repeat_ground_track'] is False
    assert 'unavailable' in current['repeat_ground_track_verdict']

def test_tle_freshness_bands_from_sample_epoch():
    import app
    from datetime import datetime, timezone
    # Hand computed from the sample TLE epoch field 24001.50000000:
    # year 24 is 2024, day 1.5 is January 1 at 12:00 UTC, because
    # day of year is 1 based and the .5 fraction is half a day.
    epoch=datetime(2024,1,1,12,tzinfo=timezone.utc)
    at_epoch=app.tle_freshness_estimate(app.SAMPLE_TLE[0],epoch)
    assert at_epoch['tle_epoch_utc']=='2024-01-01T12:00:00+00:00'
    assert at_epoch['tle_epoch_year']==2024
    assert at_epoch['tle_epoch_day_of_year']==1.5
    assert at_epoch['tle_age_hours']==0.0
    assert at_epoch['tle_freshness_band']=='fresh'
    # Band boundaries are the stated rule: fresh under 24 hours,
    # aging from 24 to 72 hours inclusive, stale over 72 hours.
    fresh=app.tle_freshness_estimate(
        app.SAMPLE_TLE[0],datetime(2024,1,2,11,tzinfo=timezone.utc))
    assert fresh['tle_age_hours']==23.0
    assert fresh['tle_freshness_band']=='fresh'
    aging=app.tle_freshness_estimate(
        app.SAMPLE_TLE[0],datetime(2024,1,2,12,tzinfo=timezone.utc))
    assert aging['tle_age_hours']==24.0
    assert aging['tle_freshness_age_days']==1.0
    assert aging['tle_freshness_band']=='aging'
    still_aging=app.tle_freshness_estimate(
        app.SAMPLE_TLE[0],datetime(2024,1,4,12,tzinfo=timezone.utc))
    assert still_aging['tle_age_hours']==72.0
    assert still_aging['tle_freshness_band']=='aging'
    stale=app.tle_freshness_estimate(
        app.SAMPLE_TLE[0],datetime(2024,1,4,13,tzinfo=timezone.utc))
    assert stale['tle_age_hours']==73.0
    assert stale['tle_freshness_band']=='stale'
    # The honesty note says error grows and pass times drift, and
    # it must not dress that up as a precise error distance.
    assert 'error grows with TLE age' in stale['tle_freshness_note']
    assert 'pass times drift' in stale['tle_freshness_note']
    assert 'no precise error distance' in stale['tle_freshness_note']
    assert 'km' not in stale['tle_freshness_note']
    # A naive now is read as UTC, same as the orbit phase estimate.
    naive=app.tle_freshness_estimate(app.SAMPLE_TLE[0],datetime(2024,1,2,12))
    assert naive['tle_age_hours']==24.0
    # Default now is the current UTC time, so the 2024 sample TLE
    # is honestly stale whenever this test runs after that epoch.
    default=app.tle_freshness_estimate(app.SAMPLE_TLE[0])
    assert default['tle_age_hours']>72
    assert default['tle_freshness_band']=='stale'

def test_tle_freshness_year_pivot_and_leap_day():
    import app, pytest
    from datetime import datetime, timezone
    # Synthetic lines carrying only the epoch columns read here.
    def line1(yy,day):
        return f"1 00000U 98067A   {yy:02d}{day:012.8f}  .00016717  00000-0  10270-3 0  9000"
    # Two digit year pivot: 57 to 99 is 1957 to 1999, 00 to 56 is
    # 2000 to 2056. Each check sits exactly on its epoch, age zero,
    # so a wrong century would show up as a huge age instead.
    for yy,year in ((57,1957),(99,1999),(0,2000),(56,2056)):
        r=app.tle_freshness_estimate(
            line1(yy,1.0),datetime(year,1,1,tzinfo=timezone.utc))
        assert r['tle_epoch_year']==year
        assert r['tle_epoch_utc']==f'{year}-01-01T00:00:00+00:00'
        assert r['tle_age_hours']==0.0
        assert r['tle_freshness_band']=='fresh'
    # Leap year day conversion: in 2024, January has 31 days, so
    # day 60 is February 29 and day 60.5 is noon that day. One day
    # later at noon on March 1 the age is exactly 24 hours.
    leap=app.tle_freshness_estimate(
        line1(24,60.5),datetime(2024,3,1,12,tzinfo=timezone.utc))
    assert leap['tle_epoch_utc']=='2024-02-29T12:00:00+00:00'
    assert leap['tle_age_hours']==24.0
    assert leap['tle_freshness_band']=='aging'
    # The same day 60.5 in non leap 2023 lands a day later on the
    # calendar, March 1 at noon, because February has 28 days.
    non_leap=app.tle_freshness_estimate(
        line1(23,60.5),datetime(2023,3,1,12,tzinfo=timezone.utc))
    assert non_leap['tle_epoch_utc']=='2023-03-01T12:00:00+00:00'
    assert non_leap['tle_age_hours']==0.0
    # Day 366 is December 31 in leap 2024, age 24 hours at the
    # start of 2025, and it does not exist in non leap 2023.
    day366=app.tle_freshness_estimate(
        line1(24,366.0),datetime(2025,1,1,tzinfo=timezone.utc))
    assert day366['tle_epoch_utc']=='2024-12-31T00:00:00+00:00'
    assert day366['tle_age_hours']==24.0
    with pytest.raises(ValueError):
        app.tle_freshness_estimate(
            line1(23,366.0),datetime(2024,1,1,tzinfo=timezone.utc))
    with pytest.raises(ValueError):
        app.tle_freshness_estimate(
            line1(24,367.0),datetime(2025,1,1,tzinfo=timezone.utc))
    with pytest.raises(ValueError):
        app.tle_freshness_estimate(
            line1(24,0.5),datetime(2024,1,1,tzinfo=timezone.utc))

def test_tle_freshness_future_epoch_flagged():
    import app, pytest
    from datetime import datetime, timezone
    # Sample epoch is January 1 2024 at 12:00 UTC, so midnight at
    # the start of that day is 12 hours before the epoch. That is
    # flagged future dated, never rounded down to fresh.
    future=app.tle_freshness_estimate(
        app.SAMPLE_TLE[0],datetime(2024,1,1,0,tzinfo=timezone.utc))
    assert future['tle_age_hours']==-12.0
    assert future['tle_freshness_age_days']==-0.5
    assert future['tle_freshness_band']=='future-dated'
    assert future['is_tle_future_dated'] is True
    assert 'flagged' in future['tle_freshness_verdict']
    assert 'error grows with TLE age' in future['tle_freshness_note']
    with pytest.raises(ValueError):
        app.tle_freshness_estimate(
            'not a tle',datetime(2024,1,1,tzinfo=timezone.utc))

def test_track_carries_tle_freshness(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    # The sample TLE epoch is in 2024, so at run time its age in
    # hours is honestly large and the band is stale, beside the
    # older tle_age_days field from the orbit phase estimate.
    assert current['tle_epoch_utc']=='2024-01-01T12:00:00+00:00'
    assert current['tle_epoch_year']==2024
    assert current['tle_age_hours']>72
    assert current['tle_freshness_band']=='stale'
    assert current['is_tle_future_dated'] is False
    assert 'error grows with TLE age' in current['tle_freshness_note']
    assert current['tle_age_days']>365
    # Unreadable epoch reports unavailable with null values, the
    # same honesty pattern as the sibling estimates in track().
    def unreadable(line1,now=None): raise ValueError('unreadable')
    monkeypatch.setattr(app,'tle_freshness_estimate',unreadable)
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    assert current['tle_epoch_utc'] is None
    assert current['tle_age_hours'] is None
    assert current['tle_freshness_band'] is None
    assert current['is_tle_future_dated'] is False
    assert 'unavailable' in current['tle_freshness_verdict']

def _tle_checksum(line):
    # Standard TLE checksum, restated in the test so the sample
    # below is verified by computing it, not by trusting the app.
    return sum(int(c) if c.isdigit() else 1 if c=='-' else 0
               for c in line[:68])%10

def test_tle_integrity_valid_sample_tle():
    import app
    # Real format ISS sample. Checksums verified by computing them
    # here from the first 68 characters of each line: line 1 sums
    # to 9 modulo 10 and line 2 to 8, matching column 69 of each.
    line1="1 25544U 98067A   24001.50000000  .00016717  00000-0  10270-3 0  9009"
    line2="2 25544  51.6400 208.9163 0006703  69.9862  25.2906 15.49560532    18"
    assert len(line1)==len(line2)==69
    assert _tle_checksum(line1)==9==int(line1[68])
    assert _tle_checksum(line2)==8==int(line2[68])
    r=app.tle_integrity_estimate(line1,line2)
    assert r['tle_integrity_valid'] is True
    assert r['tle_integrity_problems']==[]
    assert r['tle_catalog_number_line1']==25544
    assert r['tle_catalog_number_line2']==25544
    assert r['tle_catalog_numbers_match'] is True
    assert r['tle_line1_checksum_expected']==r['tle_line1_checksum_actual']==9
    assert r['tle_line2_checksum_expected']==r['tle_line2_checksum_actual']==8
    assert r['tle_line1_checksum_ok'] and r['tle_line2_checksum_ok']
    assert 'passed' in r['tle_integrity_verdict']
    # The honest note separates copying corruption from staleness
    # and from a clean copy of the wrong satellite.
    assert 'transcription corruption' in r['tle_integrity_note']
    assert 'not stale' in r['tle_integrity_note']
    assert 'wrong satellite' in r['tle_integrity_note']
    assert 'freshness is reported separately' in r['tle_integrity_note']
    # The bundled sample carries the same corrected checksums.
    assert app.SAMPLE_TLE==(line1,line2)
    assert app.tle_integrity_estimate(*app.SAMPLE_TLE)['tle_integrity_valid']

def test_tle_integrity_corrupted_digit_fails_checksum():
    import app
    line1,line2=app.SAMPLE_TLE
    # One digit mistyped in copying, inclination 51.6400 read as
    # 61.6400, raises the digit sum by 1, so the computed checksum
    # moves from 8 to 9 while column 69 still says 8.
    corrupted=line2.replace('51.6400','61.6400',1)
    assert _tle_checksum(corrupted)==9 and int(corrupted[68])==8
    r=app.tle_integrity_estimate(line1,corrupted)
    assert r['tle_integrity_valid'] is False
    assert r['tle_line1_checksum_ok'] is True
    assert r['tle_line2_checksum_ok'] is False
    assert r['tle_line2_checksum_expected']==9
    assert r['tle_line2_checksum_actual']==8
    assert any('line 2 checksum mismatch' in p
               for p in r['tle_integrity_problems'])
    assert 'failed' in r['tle_integrity_verdict']

def test_tle_integrity_catalog_mismatch_and_swapped_lines():
    import app
    line1,line2=app.SAMPLE_TLE
    # Line 2 for a different satellite, with its checksum recomputed
    # so the catalog mismatch is the only problem reported. That
    # isolation is the point: each line alone is a clean copy, the
    # pair still mixes two satellites.
    other=line2.replace('2 25544','2 25545',1)
    other=other[:68]+str(_tle_checksum(other))
    r=app.tle_integrity_estimate(line1,other)
    assert r['tle_integrity_valid'] is False
    assert r['tle_catalog_number_line1']==25544
    assert r['tle_catalog_number_line2']==25545
    assert r['tle_catalog_numbers_match'] is False
    assert r['tle_line1_checksum_ok'] and r['tle_line2_checksum_ok']
    assert len(r['tle_integrity_problems'])==1
    assert 'catalog numbers do not match' in r['tle_integrity_problems'][0]
    # Swapped lines fail on line numbers even though both checksums
    # still agree with their own contents.
    swapped=app.tle_integrity_estimate(line2,line1)
    assert swapped['tle_integrity_valid'] is False
    assert any('line number 1' in p for p in swapped['tle_integrity_problems'])
    assert any('line number 2' in p for p in swapped['tle_integrity_problems'])

def test_tle_integrity_short_and_malformed_lines_do_not_crash():
    import app
    line1,line2=app.SAMPLE_TLE
    # Truncated line 1: length reported, checksum fields honestly
    # None instead of computed from a partial line, no exception.
    r=app.tle_integrity_estimate(line1[:40],line2)
    assert r['tle_integrity_valid'] is False
    assert r['tle_line1_length']==40
    assert r['tle_line1_checksum_expected'] is None
    assert r['tle_line1_checksum_actual'] is None
    assert r['tle_line1_checksum_ok'] is False
    assert any('40 characters' in p for p in r['tle_integrity_problems'])
    # Empty, missing and non text lines are problems, not crashes.
    for bad1,bad2 in (('',''),(None,None),(123,line2),(line1,b'bytes')):
        r=app.tle_integrity_estimate(bad1,bad2)
        assert r['tle_integrity_valid'] is False
        assert r['tle_integrity_problems']
    # A non digit in column 69 is reported, with the computed
    # checksum still shown for comparison.
    r=app.tle_integrity_estimate(line1[:68]+'X',line2)
    assert r['tle_integrity_valid'] is False
    assert r['tle_line1_checksum_expected']==9
    assert r['tle_line1_checksum_actual'] is None
    assert any('not a digit' in p for p in r['tle_integrity_problems'])

def test_track_carries_tle_integrity(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    current=app.track('ISS (ZARYA)',38.8943,-77.4311)['current']
    # Integrity sits beside freshness in the same output: the
    # sample lines are a clean copy, checksums 9 and 8, even
    # though the 2024 epoch makes the freshness band stale. A
    # passing checksum never upgrades stale elements to fresh.
    assert current['tle_integrity_valid'] is True
    assert current['tle_integrity_problems']==[]
    assert current['tle_catalog_number_line1']==25544
    assert current['tle_catalog_numbers_match'] is True
    assert current['tle_line1_checksum_expected']==9
    assert current['tle_line2_checksum_expected']==8
    assert current['tle_freshness_band']=='stale'
    assert 'transcription corruption' in current['tle_integrity_note']

def test_refine_pass_timing_hand_checked_interpolation():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked: rise bracket 4 degrees at -2 min to 16 at 0 min
    # crosses 10 degrees halfway, at -1 min. Set bracket 16 at 8 min
    # to 4 at 10 min crosses halfway, at 9 min. Duration 10 minutes.
    # Peak samples 40, 50, 44 degrees fit y = 50 + 2x - 8x squared in
    # sample units, vertex at x = 0.125 samples (15 seconds after the
    # 4 minute sample) and 50.125 degrees.
    r=app.refine_pass_timing(at(-2,4),
                             [at(0,16),at(2,40),at(4,50),at(6,44),at(8,16)],
                             at(10,4))
    assert r['refined_start']==(t0-timedelta(minutes=1)).isoformat()
    assert r['refined_end']==(t0+timedelta(minutes=9)).isoformat()
    assert r['refined_duration_minutes']==10.0
    assert r['refined_peak']==(t0+timedelta(minutes=4,seconds=15)).isoformat()
    assert abs(r['refined_max_elevation_deg']-50.125)<0.011
    assert 'not exact to the second' in r['pass_timing_note']

def test_refine_pass_timing_missing_brackets_are_unavailable():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    # Already up when the window opened and still up when it closed:
    # no brackets, so every refined time is None, never invented.
    r=app.refine_pass_timing(None,[(t0,50.0)],None)
    assert r['refined_start'] is None
    assert r['refined_peak'] is None
    assert r['refined_end'] is None
    assert r['refined_max_elevation_deg'] is None
    assert r['refined_duration_minutes'] is None
    assert 'unavailable' in r['pass_timing_note']
    # Flat samples form no parabola peak and bracket no crossing.
    flat=app.refine_pass_timing((t0-timedelta(minutes=2),50.0),
                                [(t0,50.0)],
                                (t0+timedelta(minutes=2),50.0))
    assert flat['refined_peak'] is None
    assert flat['refined_start'] is None and flat['refined_end'] is None

def test_track_passes_carry_refined_timing(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    # Refined rise sits in the bracket before the first sampled time
    # above 10 degrees, refined set before the first sampled time at
    # or below it, and the parabola peak is no lower than sampled.
    assert p['refined_start']<=p['start']
    assert p['start']<p['refined_end']<=p['end']
    assert p['refined_max_elevation_deg']>=p['max_elevation_deg']-0.01
    assert p['refined_duration_minutes']>0
    assert 'not exact to the second' in p['pass_timing_note']

def test_track_truncated_pass_refined_set_unavailable(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    # Overhead for the whole synthetic window: no rise or set bracket
    # exists, so both refined times stay None with the reason stated.
    assert p['refined_start'] is None
    assert p['refined_end'] is None
    assert 'unavailable' in p['pass_timing_note']

def test_pass_direction_summary_north_wrap_hand_checked():
    import app
    # Hand check: 350 to 0 is plus 10 clockwise, 0 to 10 is plus 10,
    # total plus 20 across north. Plain subtraction, 10 minus 350,
    # would wrongly say minus 340.
    r=app.pass_direction_summary(350,0,10)
    assert r['rise_to_peak_turn_deg']==10.0
    assert r['peak_to_set_turn_deg']==10.0
    assert r['total_sweep_deg']==20.0
    assert r['sweep_direction']=='clockwise'
    assert r['crosses_north'] is True
    # Mirror image runs counterclockwise across north.
    r=app.pass_direction_summary(10,0,350)
    assert r['total_sweep_deg']==-20.0
    assert r['sweep_direction']=='counterclockwise'
    assert r['crosses_north'] is True
    # NW rise, N peak, NE set: two 45 degree legs, 90 total.
    r=app.pass_direction_summary(315,0,45)
    assert (r['rise_compass'],r['peak_compass'],r['set_compass'])==('NW','N','NE')
    assert r['total_sweep_deg']==90.0 and r['crosses_north'] is True
    assert 'sweeping 90.0 degrees clockwise across north' in r['pass_direction_verdict']

def test_pass_direction_summary_peak_disambiguates_and_normalizes():
    import app
    # Same endpoints, opposite routes: through north is plus 180
    # clockwise, through south is minus 180 counterclockwise. Only
    # the peak azimuth can tell them apart.
    north=app.pass_direction_summary(270,0,90)
    south=app.pass_direction_summary(270,180,90)
    assert north['total_sweep_deg']==180.0 and north['crosses_north'] is True
    assert south['total_sweep_deg']==-180.0 and south['crosses_north'] is False
    assert south['sweep_direction']=='counterclockwise'
    # No wrap: 180 to 190 to 200 is plus 20, never near north.
    r=app.pass_direction_summary(180,190,200)
    assert r['total_sweep_deg']==20.0 and r['crosses_north'] is False
    # Out of range azimuths normalize: minus 10, 360, 370 is the
    # same 350, 0, 10 case as above.
    r=app.pass_direction_summary(-10,360,370)
    assert (r['rise_azimuth_deg'],r['peak_azimuth_deg'],r['set_azimuth_deg'])==(350.0,0.0,10.0)
    assert r['total_sweep_deg']==20.0
    # A 3 degree total sweep is called nearly straight, not a turn.
    r=app.pass_direction_summary(100,102,103)
    assert r['total_sweep_deg']==3.0
    assert r['sweep_direction']=='nearly straight'

def test_pass_direction_summary_ambiguous_and_bad_input_never_raise():
    import app, math
    # A leg of exactly 180 degrees is equally short both ways, so
    # the sweep is ambiguous instead of a guessed sign.
    r=app.pass_direction_summary(0,180,270)
    assert r['sweep_direction']=='ambiguous'
    assert r['total_sweep_deg'] is None and r['crosses_north'] is None
    assert 'ambiguous' in r['pass_direction_verdict']
    for bad in [(None,0,10),(350,math.nan,10),(350,0,'north'),(True,0,10)]:
        r=app.pass_direction_summary(*bad)
        assert r['total_sweep_deg'] is None
        assert 'unavailable' in r['pass_direction_verdict']
        assert 'not the continuous track' in r['pass_direction_note']

def test_track_passes_carry_direction_summary(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    d=p['direction_summary']
    # Summary azimuths are the same sampled directions already shown.
    assert d['rise_azimuth_deg']==p['start_direction']['azimuth_deg']
    assert d['peak_azimuth_deg']==p['peak_direction']['azimuth_deg']
    assert d['set_azimuth_deg']==p['end_direction']['azimuth_deg']
    if d['total_sweep_deg'] is not None:
        assert abs(d['rise_to_peak_turn_deg']+d['peak_to_set_turn_deg']
                   -d['total_sweep_deg'])<0.11
        assert d['sweep_magnitude_deg']==abs(d['total_sweep_deg'])
    assert d['pass_direction_verdict'].startswith('look ')

def test_pass_elevation_durations_hand_checked_crossings():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked on the same synthetic pass as the timing
    # refinement test. Above 10 degrees: 4 to 16 crosses halfway
    # at minus 1 minute, 16 to 4 crosses halfway at 9 minutes, so
    # 10.0 minutes, matching the refined duration. Above 20: 16 to
    # 40 crosses at one sixth of the segment, 0.333 minutes, and
    # 44 down to 16 crosses at six sevenths, 7.714 minutes, so
    # 7.381 minutes, reported 7.38. Above 30: 16 to 40 crosses at
    # seven twelfths, 1.167 minutes, and 44 down to 16 crosses
    # halfway, 7.0 minutes, so 5.833 minutes, reported 5.83.
    r=app.pass_elevation_durations(
        at(-2,4),[at(0,16),at(2,40),at(4,50),at(6,44),at(8,16)],at(10,4))
    assert r['minutes_above_10_deg']==10.0
    assert r['minutes_above_20_deg']==7.38
    assert r['minutes_above_30_deg']==5.83
    assert r['elevation_durations_available'] is True
    assert r['elevation_duration_thresholds_deg']==[10,20,30]
    assert 'above 30 degrees for 5.83 minutes' in r['elevation_duration_verdict']
    # Nested thresholds: higher always means less or equal time.
    assert r['minutes_above_10_deg']>=r['minutes_above_20_deg']>=r['minutes_above_30_deg']
    assert 'not exact' in r['elevation_duration_note']
    assert 'TLE age can shift the whole pass' in r['elevation_duration_note']

def test_pass_elevation_durations_never_reaches_30_full_pass():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked low pass peaking at 25 degrees, fully bracketed.
    # Above 10: 0 to 15 crosses at minus 0.667 minutes, 15 down to
    # 5 crosses at 5.0 minutes, so 5.667 minutes, reported 5.67.
    # Above 20: 15 to 25 crosses halfway at 1.0 minute, 25 down to
    # 15 crosses halfway at 3.0 minutes, so exactly 2.0 minutes.
    # It never reaches 30, and because the full pass was observed
    # that is an honest 0.0, not unavailable.
    r=app.pass_elevation_durations(
        at(-2,0),[at(0,15),at(2,25),at(4,15)],at(6,5))
    assert r['minutes_above_10_deg']==5.67
    assert r['minutes_above_20_deg']==2.0
    assert r['minutes_above_30_deg']==0.0
    assert r['elevation_durations_available'] is True

def test_pass_elevation_durations_truncated_and_missing_unavailable():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    samples=[at(0,15),at(2,25),at(4,15)]
    # Same low pass truncated at either window edge. The observed
    # samples never reach 30 degrees, but the unobserved part
    # might have, so every duration is None, never a claimed 0.0.
    # That is the difference from the fully observed case above.
    for pre,end in ((None,at(6,5)),(at(-2,0),None),(None,None)):
        r=app.pass_elevation_durations(pre,samples,end)
        assert r['minutes_above_10_deg'] is None
        assert r['minutes_above_20_deg'] is None
        assert r['minutes_above_30_deg'] is None
        assert r['elevation_durations_available'] is False
        assert 'truncated' in r['elevation_duration_verdict']
        assert 'not even zero' in r['elevation_duration_verdict']
    # Missing, unreadable and gapped samples are unavailable too,
    # never interpolated over or guessed.
    for pre,bad,end in ((at(-2,0),[],at(6,5)),
                        (at(-2,0),None,at(6,5)),
                        (at(-2,0),[at(0,math.nan)],at(6,5)),
                        (at(-2,0),[at(0,15),at(6,15)],at(8,5)),
                        (at(-2,15),samples,at(6,5))):
        r=app.pass_elevation_durations(pre,bad,end)
        assert r['minutes_above_10_deg'] is None
        assert r['minutes_above_30_deg'] is None
        assert r['elevation_durations_available'] is False
        assert r['elevation_duration_verdict'].startswith('unavailable, ')

def test_track_passes_carry_elevation_durations(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['elevation_durations_available'] is True
    assert p['minutes_above_10_deg']>=p['minutes_above_20_deg']>=p['minutes_above_30_deg']>=0
    # The 10 degree duration is the same linear crossing math as
    # the refined duration, so the two agree to rounding.
    assert abs(p['minutes_above_10_deg']-p['refined_duration_minutes'])<0.011
    assert 'above 10 degrees for' in p['elevation_duration_verdict']
    assert 'TLE age can shift the whole pass' in p['elevation_duration_note']
    # Overhead for the whole synthetic window: the pass is
    # truncated at both edges, so durations stay unavailable in
    # the pass dict instead of being invented.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['elevation_durations_available'] is False
    assert p['minutes_above_10_deg'] is None
    assert p['minutes_above_30_deg'] is None
    assert 'truncated' in p['elevation_duration_verdict']

def test_pass_closest_approach_hand_checked_after_peak():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,range_km):
        return (t0+timedelta(minutes=minutes),el,range_km)
    # Hand checked synthetic pass on the 2 minute grid. Peak
    # elevation sample is 50 degrees at 4 minutes with range
    # 620 km, but the smallest sampled range is 580 km at
    # 6 minutes, one sample later. So the offset is plus
    # 2.0 minutes and the peak sample range minus closest is
    # 620 minus 580, exactly 40.0 km. Rise sample range is the
    # first sample, 1800 km, set sample range the last, 1700 km.
    samples=[at(0,16,1800),at(2,40,900),at(4,50,620),
             at(6,44,580),at(8,16,1700)]
    r=app.pass_closest_approach(samples,t0+timedelta(minutes=4))
    assert r['closest_approach_available'] is True
    assert r['sampled_closest_range_km']==580.0
    assert r['closest_approach_time']==(t0+timedelta(minutes=6)).isoformat()
    assert r['closest_offset_from_peak_elevation_minutes']==2.0
    assert r['range_at_peak_elevation_sample_km']==620.0
    assert r['peak_sample_range_minus_closest_km']==40.0
    assert r['rise_sample_range_km']==1800.0
    assert r['set_sample_range_km']==1700.0
    assert r['closest_approach_sample_count']==5
    assert r['closest_approach_tie_count']==1
    assert '2.0 minutes after the peak elevation sample' in r['closest_approach_verdict']
    assert 'upper bound on the true closest approach' in r['closest_approach_note']
    assert 'may not coincide' in r['closest_approach_note']

def test_pass_closest_approach_before_peak_coinciding_and_tie():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,range_km):
        return (t0+timedelta(minutes=minutes),el,range_km)
    # Closest sample before the peak: 700 km at 2 minutes against
    # peak elevation at 4 minutes with range 750 km, so offset
    # minus 2.0 minutes and a 50.0 km difference.
    r=app.pass_closest_approach(
        [at(0,15,1500),at(2,30,700),at(4,45,750)],
        t0+timedelta(minutes=4))
    assert r['sampled_closest_range_km']==700.0
    assert r['closest_offset_from_peak_elevation_minutes']==-2.0
    assert r['peak_sample_range_minus_closest_km']==50.0
    assert '2.0 minutes before the peak elevation sample' in r['closest_approach_verdict']
    # Coinciding case: smallest range at the peak sample itself,
    # offset 0.0 and difference 0.0.
    r=app.pass_closest_approach(
        [at(0,15,1500),at(2,45,600),at(4,20,1200)],
        t0+timedelta(minutes=2))
    assert r['closest_offset_from_peak_elevation_minutes']==0.0
    assert r['peak_sample_range_minus_closest_km']==0.0
    assert 'at the peak elevation sample' in r['closest_approach_verdict']
    # Tie: two samples share the 600 km minimum, the earliest is
    # reported and the tie is stated, never silently picked.
    r=app.pass_closest_approach(
        [at(0,15,900),at(2,40,600),at(4,50,600),at(6,15,900)],
        t0+timedelta(minutes=4))
    assert r['closest_approach_tie_count']==2
    assert r['closest_approach_time']==(t0+timedelta(minutes=2)).isoformat()
    assert r['closest_offset_from_peak_elevation_minutes']==-2.0
    assert 'earliest of 2 tied closest samples' in r['closest_approach_verdict']

def test_pass_closest_approach_truncated_and_bad_input_unavailable():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,range_km):
        return (t0+timedelta(minutes=minutes),el,range_km)
    samples=[at(0,15,1500),at(2,45,600),at(4,20,1200)]
    peak=t0+timedelta(minutes=2)
    # Truncated pass: an unobserved part could hold a closer
    # sample, so the observed 600 km minimum is not claimed.
    r=app.pass_closest_approach(samples,peak,complete=False)
    assert r['closest_approach_available'] is False
    assert r['sampled_closest_range_km'] is None
    assert r['closest_offset_from_peak_elevation_minutes'] is None
    assert 'truncated' in r['closest_approach_verdict']
    # Missing, unreadable, gapped, out of order, out of pass and
    # peak mismatched input all return unavailable, never raise.
    bad_cases=[(None,peak),([],peak),('nope',peak),
               ([at(0,15,1500),at(2,45,math.nan)],peak),
               ([at(0,15,1500),at(2,45,-600)],peak),
               ([at(0,10,1500),at(2,45,600)],peak),
               ([at(0,15,1500),at(6,45,600)],t0+timedelta(minutes=6)),
               ([at(2,45,600),at(0,15,1500)],t0+timedelta(minutes=2)),
               ([(t0,45)],t0),
               (samples,None),
               (samples,t0),
               (samples,'peak')]
    for bad_samples,bad_peak in bad_cases:
        r=app.pass_closest_approach(bad_samples,bad_peak)
        assert r['closest_approach_available'] is False
        assert r['sampled_closest_range_km'] is None
        assert r['rise_sample_range_km'] is None
        assert r['set_sample_range_km'] is None
        assert r['closest_approach_verdict'].startswith('unavailable, ')
        assert 'upper bound' in r['closest_approach_note']

def test_track_passes_carry_closest_approach(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['closest_approach_available'] is True
    # The sampled closest range can only match or beat the range
    # at the peak elevation sample, and rise and set samples sit
    # near the 10 degree edges so their ranges are larger.
    assert p['sampled_closest_range_km']<=p['range_at_peak_elevation_sample_km']
    assert p['peak_sample_range_minus_closest_km']>=0
    assert p['rise_sample_range_km']>p['sampled_closest_range_km']
    assert p['set_sample_range_km']>p['sampled_closest_range_km']
    assert p['closest_approach_sample_count']>=1
    assert 'sampled closest approach' in p['closest_approach_verdict']
    assert 'upper bound on the true closest approach' in p['closest_approach_note']
    # Overhead for the whole synthetic window: truncated at both
    # edges, so closest approach stays unavailable in the pass
    # dict instead of claiming the observed minimum.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['closest_approach_available'] is False
    assert p['sampled_closest_range_km'] is None
    assert 'truncated' in p['closest_approach_verdict']

def test_pass_mean_elevation_hand_checked_time_weighted():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked on the same synthetic pass as the durations
    # test. Above 10 degrees from minus 1 to 9 minutes, so 10.0
    # minutes. Trapezoid areas in degree minutes, rise and set
    # segments clipped at the 10 degree crossings: 13 (10 to 16
    # over 1 minute) plus 56 plus 90 plus 94 plus 60 plus 13
    # (16 to 10 over 1 minute) equals 326, and 326 over 10.0 is
    # a mean of exactly 32.6 degrees. That is not the plain
    # sample average, (16+40+50+44+16)/5 = 33.2, because the
    # mean is weighted by time and includes the clipped edges.
    r=app.pass_mean_elevation(
        at(-2,4),[at(0,16),at(2,40),at(4,50),at(6,44),at(8,16)],at(10,4))
    assert r['mean_elevation_available'] is True
    assert r['mean_elevation_above_10_deg']==32.6
    assert r['mean_excess_above_10_deg']==22.6
    assert r['peak_minus_mean_elevation_deg']==17.4
    assert r['mean_elevation_duration_minutes']==10.0
    assert r['mean_elevation_threshold_deg']==10
    assert r['mean_elevation_sample_count']==5
    assert 'mean elevation while above 10 degrees is 32.6 degrees' in r['mean_elevation_verdict']
    assert 'time weighted mean' in r['mean_elevation_note']
    assert 'not exact' in r['mean_elevation_note']
    assert 'TLE age can shift the whole pass' in r['mean_elevation_note']

def test_pass_mean_elevation_low_and_single_sample():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked low pass peaking at 25 degrees. Above 10 from
    # minus 0.667 to 5.0 minutes, 5.667 minutes. Areas: clipped
    # rise 12.5 average over 0.667 minutes is 8.333, then 40,
    # then 40, then clipped set 12.5 over 1 minute, total
    # 100.833 degree minutes. 100.833 over 5.667 is 17.794,
    # reported 17.79, excess 7.79, peak minus mean 7.21.
    r=app.pass_mean_elevation(
        at(-2,0),[at(0,15),at(2,25),at(4,15)],at(6,5))
    assert r['mean_elevation_above_10_deg']==17.79
    assert r['mean_excess_above_10_deg']==7.79
    assert r['peak_minus_mean_elevation_deg']==7.21
    assert r['mean_elevation_duration_minutes']==5.67
    # Single sample pass: 4 to 16 to 4 crosses 10 halfway on
    # both sides, 2.0 minutes above, two trapezoids averaging
    # 13 degrees, so the mean is exactly 13.0.
    r=app.pass_mean_elevation(at(-2,4),[at(0,16)],at(2,4))
    assert r['mean_elevation_above_10_deg']==13.0
    assert r['mean_elevation_duration_minutes']==2.0
    assert r['mean_elevation_sample_count']==1
    # The mean always sits between the threshold and the peak.
    assert 10<r['mean_elevation_above_10_deg']<16

def test_pass_mean_elevation_truncated_and_bad_input_unavailable():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    samples=[at(0,15),at(2,25),at(4,15)]
    # Truncated at either window edge: the unobserved part could
    # raise or lower the true mean, so no observed only average
    # is claimed as the pass mean.
    for pre,end in ((None,at(6,5)),(at(-2,0),None),(None,None)):
        r=app.pass_mean_elevation(pre,samples,end)
        assert r['mean_elevation_available'] is False
        assert r['mean_elevation_above_10_deg'] is None
        assert r['mean_excess_above_10_deg'] is None
        assert 'truncated' in r['mean_elevation_verdict']
    # Missing, unreadable, gapped, out of order, out of pass and
    # unbracketed input all return unavailable, never raise.
    for pre,bad,end in ((at(-2,0),[],at(6,5)),
                        (at(-2,0),None,at(6,5)),
                        (at(-2,0),'nope',at(6,5)),
                        (at(-2,0),[at(0,math.nan)],at(6,5)),
                        (at(-2,0),[at(0,True)],at(6,5)),
                        (at(-2,0),[at(0,10)],at(6,5)),
                        (at(-2,0),[at(0,95)],at(6,5)),
                        (at(-2,0),[at(0,15),at(6,15)],at(8,5)),
                        (at(-2,0),[at(2,25),at(0,15)],at(6,5)),
                        (at(-2,15),samples,at(6,5)),
                        (at(-2,0),samples,at(6,15)),
                        ((t0,),samples,at(6,5))):
        r=app.pass_mean_elevation(pre,bad,end)
        assert r['mean_elevation_available'] is False
        assert r['mean_elevation_above_10_deg'] is None
        assert r['peak_minus_mean_elevation_deg'] is None
        assert r['mean_elevation_verdict'].startswith('unavailable, ')
        assert 'time weighted mean' in r['mean_elevation_note']

def test_track_passes_carry_mean_elevation(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['mean_elevation_available'] is True
    # The mean sits above the 10 degree threshold and at or
    # below the sampled peak, and its duration basis is the
    # same above 10 minutes the durations report.
    assert 10<p['mean_elevation_above_10_deg']<=p['max_elevation_deg']
    assert p['mean_excess_above_10_deg']>0
    assert p['peak_minus_mean_elevation_deg']>=0
    assert abs(p['mean_elevation_duration_minutes']
               -p['minutes_above_10_deg'])<0.011
    assert 'mean elevation while above 10 degrees is' in p['mean_elevation_verdict']
    assert 'not exact' in p['mean_elevation_note']
    # Overhead for the whole synthetic window: truncated at both
    # edges, so mean elevation stays unavailable in the pass
    # dict instead of averaging only the observed part.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['mean_elevation_available'] is False
    assert p['mean_elevation_above_10_deg'] is None
    assert 'truncated' in p['mean_elevation_verdict']

def test_pass_elevation_rates_hand_checked_segments():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked on the same synthetic pass as the durations
    # and mean tests. Segment slopes in degrees per minute over
    # each 2 minute segment: plus 6 (4 to 16), plus 12 (16 to
    # 40), plus 5 (40 to 50), minus 3 (50 to 44), minus 14 (44
    # to 16), minus 6 (16 to 4). Steepest climb is 12.0 on the
    # 0 to 2 minute segment, steepest descent is 14.0 on the 6
    # to 8 minute segment, fastest sampled change 14.0, which
    # is one degree every 60/14 = 4.29 seconds. The 10 degree
    # crossings sit at minus 1 and plus 9 minutes and the peak
    # sample is 50 degrees at 4 minutes, so the average climb
    # and average descent are both (50 minus 10) over 5 minutes,
    # exactly 8.0 degrees per minute, even though the steepest
    # segments are not symmetric.
    r=app.pass_elevation_rates(
        at(-2,4),[at(0,16),at(2,40),at(4,50),at(6,44),at(8,16)],at(10,4))
    assert r['elevation_rates_available'] is True
    assert r['steepest_climb_deg_per_min']==12.0
    assert r['steepest_climb_segment_start']==at(0,0)[0].isoformat()
    assert r['steepest_climb_segment_end']==at(2,0)[0].isoformat()
    assert r['steepest_climb_tie_count']==1
    assert r['steepest_descent_deg_per_min']==14.0
    assert r['steepest_descent_segment_start']==at(6,0)[0].isoformat()
    assert r['steepest_descent_segment_end']==at(8,0)[0].isoformat()
    assert r['steepest_descent_tie_count']==1
    assert r['average_climb_deg_per_min']==8.0
    assert r['average_descent_deg_per_min']==8.0
    assert r['fastest_sampled_change_deg_per_min']==14.0
    assert r['fastest_sampled_seconds_per_degree']==4.29
    assert r['elevation_rate_threshold_deg']==10
    assert r['elevation_rate_sample_count']==5
    assert 'steepest sampled climb 12.0 degrees per minute' in r['elevation_rate_verdict']
    assert 'one degree every 4.29 seconds' in r['elevation_rate_verdict']
    assert 'lower bound on the true peak elevation rate' in r['elevation_rate_note']
    assert 'TLE age can shift the whole pass' in r['elevation_rate_note']

def test_pass_elevation_rates_low_single_and_tie():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked low pass peaking at 25 degrees. Slopes: plus
    # 7.5 (0 to 15), plus 5 (15 to 25), minus 5 (25 to 15),
    # minus 5 (15 to 5). Steepest climb 7.5, steepest descent
    # 5.0 with the two falling segments tied, earliest shown.
    # Rise crossing at minus 0.667 minutes, peak 25 at 2
    # minutes, average climb 15 over 2.667 = 5.625 exactly,
    # reported 5.62. Set crossing
    # at 5 minutes, average descent 15 over 3 = 5.0. Fastest
    # 7.5 degrees per minute is one degree every 8.0 seconds.
    r=app.pass_elevation_rates(
        at(-2,0),[at(0,15),at(2,25),at(4,15)],at(6,5))
    assert r['steepest_climb_deg_per_min']==7.5
    assert r['steepest_descent_deg_per_min']==5.0
    assert r['steepest_descent_tie_count']==2
    assert r['steepest_descent_segment_start']==at(2,0)[0].isoformat()
    assert r['average_climb_deg_per_min']==5.62
    assert r['average_descent_deg_per_min']==5.0
    assert r['fastest_sampled_seconds_per_degree']==8.0
    assert 'tie for steepest' in r['elevation_rate_verdict']
    # Single sample pass: 4 to 16 to 4 gives plus 6 and minus 6
    # degree per minute segments, crossings 1 minute either
    # side of the peak sample, so both average rates are 6.0.
    r=app.pass_elevation_rates(at(-2,4),[at(0,16)],at(2,4))
    assert r['steepest_climb_deg_per_min']==6.0
    assert r['steepest_descent_deg_per_min']==6.0
    assert r['average_climb_deg_per_min']==6.0
    assert r['average_descent_deg_per_min']==6.0
    assert r['fastest_sampled_seconds_per_degree']==10.0
    assert r['elevation_rate_sample_count']==1

def test_pass_elevation_rates_truncated_and_bad_input_unavailable():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    samples=[at(0,15),at(2,25),at(4,15)]
    # Truncated at either window edge: an unobserved part could
    # hold a steeper segment, so no observed only slope is
    # claimed as the pass rate.
    for pre,end in ((None,at(6,5)),(at(-2,0),None),(None,None)):
        r=app.pass_elevation_rates(pre,samples,end)
        assert r['elevation_rates_available'] is False
        assert r['steepest_climb_deg_per_min'] is None
        assert r['steepest_descent_deg_per_min'] is None
        assert 'truncated' in r['elevation_rate_verdict']
    # Missing, unreadable, gapped, out of order, out of pass and
    # unbracketed input all return unavailable, never raise.
    for pre,bad,end in ((at(-2,0),[],at(6,5)),
                        (at(-2,0),None,at(6,5)),
                        (at(-2,0),'nope',at(6,5)),
                        (at(-2,0),[at(0,math.nan)],at(6,5)),
                        (at(-2,0),[at(0,True)],at(6,5)),
                        (at(-2,0),[at(0,10)],at(6,5)),
                        (at(-2,0),[at(0,95)],at(6,5)),
                        (at(-2,0),[at(0,15),at(6,15)],at(8,5)),
                        (at(-2,0),[at(2,25),at(0,15)],at(6,5)),
                        (at(-2,15),samples,at(6,5)),
                        (at(-2,0),samples,at(6,15)),
                        ((t0,),samples,at(6,5))):
        r=app.pass_elevation_rates(pre,bad,end)
        assert r['elevation_rates_available'] is False
        assert r['fastest_sampled_change_deg_per_min'] is None
        assert r['average_climb_deg_per_min'] is None
        assert r['elevation_rate_verdict'].startswith('unavailable, ')
        assert 'lower bound' in r['elevation_rate_note']

def test_track_passes_carry_elevation_rates(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['elevation_rates_available'] is True
    # Both directions exist in a bracketed pass, the fastest
    # sampled change is the larger of the two steepest segment
    # magnitudes, and the seconds per degree pace matches it.
    assert p['steepest_climb_deg_per_min']>0
    assert p['steepest_descent_deg_per_min']>0
    assert p['fastest_sampled_change_deg_per_min']==max(
        p['steepest_climb_deg_per_min'],
        p['steepest_descent_deg_per_min'])
    assert abs(p['fastest_sampled_seconds_per_degree']
               -60/p['fastest_sampled_change_deg_per_min'])<0.02
    assert p['average_climb_deg_per_min']>0
    assert p['average_descent_deg_per_min']>0
    assert 'steepest sampled climb' in p['elevation_rate_verdict']
    assert 'lower bound' in p['elevation_rate_note']
    # Overhead for the whole synthetic window: truncated at both
    # edges, so elevation rates stay unavailable in the pass
    # dict instead of claiming the observed slopes.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['elevation_rates_available'] is False
    assert p['steepest_climb_deg_per_min'] is None
    assert 'truncated' in p['elevation_rate_verdict']

def test_pass_azimuth_sweep_wrap_hand_checked():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,az): return (t0+timedelta(minutes=minutes),el,az)
    # Hand checked wrap case. Azimuths 350, 355, 10, 30, 50
    # degrees at 2 minute steps. Signed smallest turns: plus 5,
    # plus 15 across north (355 to 10, not minus 345), plus 20,
    # plus 20. Total plus 60 degrees clockwise across north, not
    # the minus 300 plain last minus first subtraction gives.
    # Gross travel is also 60, duration first to last sample is
    # 8 minutes, average net rate 60 over 8 = 7.5 degrees per
    # minute. Segment rates 2.5, 7.5, 10.0, 10.0 degrees per
    # minute, so the steepest is 10.0 clockwise with the 4 to 6
    # and 6 to 8 minute segments tied, earliest shown.
    r=app.pass_azimuth_sweep(
        [at(0,16,350),at(2,40,355),at(4,50,10),at(6,44,30),
         at(8,16,50)])
    assert r['azimuth_sweep_available'] is True
    assert r['azimuth_total_change_deg']==60.0
    assert r['azimuth_sweep_magnitude_deg']==60.0
    assert r['azimuth_gross_travel_deg']==60.0
    assert r['azimuth_sweep_direction']=='clockwise'
    assert r['azimuth_crosses_north'] is True
    assert r['azimuth_average_net_rate_deg_per_min']==7.5
    assert r['steepest_azimuth_rate_deg_per_min']==10.0
    assert r['steepest_azimuth_signed_rate_deg_per_min']==10.0
    assert r['steepest_azimuth_segment_start']==at(4,0,0)[0].isoformat()
    assert r['steepest_azimuth_segment_end']==at(6,0,0)[0].isoformat()
    assert r['steepest_azimuth_segment_start_azimuth_deg']==10.0
    assert r['steepest_azimuth_segment_end_azimuth_deg']==30.0
    assert r['steepest_azimuth_direction']=='clockwise'
    assert r['steepest_azimuth_tie_count']==2
    assert r['azimuth_sweep_duration_minutes']==8.0
    assert r['azimuth_sweep_sample_count']==5
    assert '60.0 degrees net clockwise across north' in r['azimuth_sweep_verdict']
    assert 'tie for steepest' in r['azimuth_sweep_verdict']
    assert 'lower bound on the true peak azimuth rate' in r['azimuth_sweep_note']
    assert 'grows without bound near the zenith' in r['azimuth_sweep_note']

def test_pass_azimuth_sweep_counterclockwise_and_net_zero():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,az): return (t0+timedelta(minutes=minutes),el,az)
    # Hand checked counterclockwise: 80 to 60 to 45 degrees is
    # turns of minus 20 and minus 15, total minus 35 over
    # 4 minutes, average net minus 8.75 degrees per minute,
    # steepest segment 10.0 degrees per minute counterclockwise
    # on the first segment, no north crossing.
    r=app.pass_azimuth_sweep([at(0,20,80),at(2,40,60),at(4,20,45)])
    assert r['azimuth_total_change_deg']==-35.0
    assert r['azimuth_gross_travel_deg']==35.0
    assert r['azimuth_sweep_direction']=='counterclockwise'
    assert r['azimuth_crosses_north'] is False
    assert r['azimuth_average_net_rate_deg_per_min']==-8.75
    assert r['steepest_azimuth_rate_deg_per_min']==10.0
    assert r['steepest_azimuth_signed_rate_deg_per_min']==-10.0
    assert r['steepest_azimuth_direction']=='counterclockwise'
    assert r['steepest_azimuth_tie_count']==1
    # Turns that cancel: 350 to 10 to 350 is plus 20 across
    # north then minus 20 back, net zero but gross travel
    # 40 degrees, so the pass moved even though the net total
    # is zero. Both segments run at 10.0 degrees per minute.
    r=app.pass_azimuth_sweep([at(0,20,350),at(2,40,10),at(4,20,350)])
    assert r['azimuth_total_change_deg']==0.0
    assert r['azimuth_gross_travel_deg']==40.0
    assert r['azimuth_sweep_direction']=='net zero'
    assert r['azimuth_crosses_north'] is True
    assert r['steepest_azimuth_tie_count']==2
    assert r['steepest_azimuth_segment_start_azimuth_deg']==350.0
    assert r['steepest_azimuth_segment_end_azimuth_deg']==10.0

def test_pass_azimuth_sweep_truncated_and_bad_input_unavailable():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,az): return (t0+timedelta(minutes=minutes),el,az)
    samples=[at(0,20,80),at(2,40,60),at(4,20,45)]
    # Truncated at a window edge: the unobserved part could add
    # sweep or hold a steeper segment, so no observed only sweep
    # is claimed as the pass sweep.
    r=app.pass_azimuth_sweep(samples,complete=False)
    assert r['azimuth_sweep_available'] is False
    assert r['azimuth_total_change_deg'] is None
    assert 'truncated' in r['azimuth_sweep_verdict']
    # Missing, single sample, unreadable, out of pass, zenith,
    # gapped, out of order and exactly 180 degree segment input
    # all return unavailable, never raise. The 180 degree case
    # is 0 to 180, where both directions are equally short.
    for bad in ([],
                None,
                'nope',
                [at(0,20,80)],
                [at(0,20,math.nan),at(2,40,60)],
                [at(0,20,True),at(2,40,60)],
                [at(0,10,80),at(2,40,60)],
                [at(0,95,80),at(2,40,60)],
                [at(0,90,80),at(2,40,60)],
                [at(0,20,80),at(6,40,60)],
                [at(2,40,60),at(0,20,80)],
                [at(0,20,0),at(2,40,180)],
                [(t0,20),at(2,40,60)]):
        r=app.pass_azimuth_sweep(bad)
        assert r['azimuth_sweep_available'] is False
        assert r['azimuth_total_change_deg'] is None
        assert r['steepest_azimuth_rate_deg_per_min'] is None
        assert r['azimuth_sweep_verdict'].startswith('unavailable, ')
        assert 'lower bound' in r['azimuth_sweep_note']

def test_track_passes_carry_azimuth_sweep(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['azimuth_sweep_available'] is True
    # Net change cannot exceed gross travel, and the steepest
    # sampled segment rate is at least the average net rate
    # magnitude, since it is the largest segment average.
    assert abs(p['azimuth_total_change_deg'])<=p['azimuth_gross_travel_deg']
    assert p['steepest_azimuth_rate_deg_per_min']>=abs(
        p['azimuth_average_net_rate_deg_per_min'])-0.01
    assert p['azimuth_sweep_sample_count']>=2
    assert 'azimuth changes by' in p['azimuth_sweep_verdict']
    assert 'lower bound' in p['azimuth_sweep_note']
    # Overhead for the whole synthetic window: truncated at both
    # edges, so the azimuth sweep stays unavailable in the pass
    # dict instead of claiming the observed part.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['azimuth_sweep_available'] is False
    assert p['azimuth_total_change_deg'] is None
    assert 'truncated' in p['azimuth_sweep_verdict']

def test_pass_angular_speed_hand_checked():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,az): return (t0+timedelta(minutes=minutes),el,az)
    # Hand checked with cos(separation) equals sin(el1) sin(el2)
    # plus cos(el1) cos(el2) cos(azimuth difference). Samples
    # (el, az) 16/350, 40/355, 50/10, 44/30, 16/50 at 2 minute
    # steps give segment separations about 24.39, 14.53, 14.84
    # and 32.73 degrees, a sampled angular path of about 86.49
    # degrees over 8 minutes, average 10.81 degrees per minute.
    # The direct first to last separation is only about 57.45
    # degrees, because the path curves across the sky. Fastest
    # segment is the last, 32.73 over 2 minutes = 16.36 degrees
    # per minute, one degree every 3.67 seconds.
    r=app.pass_angular_speed(
        [at(0,16,350),at(2,40,355),at(4,50,10),at(6,44,30),
         at(8,16,50)])
    assert r['angular_speed_available'] is True
    assert r['angular_path_deg']==86.5
    assert r['angular_direct_separation_deg']==57.5
    assert r['angular_average_rate_deg_per_min']==10.81
    assert r['fastest_angular_rate_deg_per_min']==16.36
    assert r['fastest_angular_seconds_per_degree']==3.67
    assert r['fastest_angular_segment_start']==at(6,0,0)[0].isoformat()
    assert r['fastest_angular_segment_end']==at(8,0,0)[0].isoformat()
    assert r['fastest_angular_segment_start_elevation_deg']==44.0
    assert r['fastest_angular_segment_end_elevation_deg']==16.0
    assert r['fastest_angular_segment_start_azimuth_deg']==30.0
    assert r['fastest_angular_segment_end_azimuth_deg']==50.0
    assert r['fastest_angular_segment_separation_deg']==32.7
    assert r['fastest_angular_tie_count']==1
    assert r['angular_speed_duration_minutes']==8.0
    assert r['angular_speed_sample_count']==5
    assert 'sampled angular path 86.5 degrees' in r['angular_speed_verdict']
    assert 'one degree every 3.67 seconds' in r['angular_speed_verdict']
    assert 'lower bounds on the true angular path' in r['angular_speed_note']
    assert 'TLE age can shift the whole pass' in r['angular_speed_note']

def test_pass_angular_speed_axis_cases():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,az): return (t0+timedelta(minutes=minutes),el,az)
    # Pure elevation change at fixed azimuth: separations are
    # exactly the elevation differences, 24 then 10 degrees,
    # path and direct separation both 34.0, average 8.5 degrees
    # per minute, fastest 12.0, one degree every 5.0 seconds.
    r=app.pass_angular_speed([at(0,16,90),at(2,40,90),at(4,50,90)])
    assert r['angular_path_deg']==34.0
    assert r['angular_direct_separation_deg']==34.0
    assert r['angular_average_rate_deg_per_min']==8.5
    assert r['fastest_angular_rate_deg_per_min']==12.0
    assert r['fastest_angular_seconds_per_degree']==5.0
    # Pure azimuth swing at high elevation covers less sky:
    # el 60, az 0 to 60 gives cos(separation) = 0.75 + 0.25
    # times cos(60) = 0.875, separation about 28.96 degrees,
    # not 60 and not the 30 degree flat shortcut. Rate 14.48
    # degrees per minute over the 2 minute segment.
    r=app.pass_angular_speed([at(0,60,0),at(2,60,60)])
    assert r['angular_path_deg']==29.0
    assert r['angular_average_rate_deg_per_min']==14.48
    assert r['fastest_angular_seconds_per_degree']==4.14
    # Wrap across north at el 30, az 350 to 10: cos(separation)
    # = 0.25 + 0.75 cos(20) = about 0.95477, separation about
    # 17.30 degrees, rate 8.65 degrees per minute.
    r=app.pass_angular_speed([at(0,30,350),at(2,30,10)])
    assert r['angular_path_deg']==17.3
    assert r['angular_average_rate_deg_per_min']==8.65
    # Opposite azimuths at el 45: cos(separation) = 0.5 - 0.5
    # = 0, so the separation is exactly 90 degrees.
    r=app.pass_angular_speed([at(0,45,0),at(2,45,180)])
    assert r['angular_path_deg']==90.0
    assert r['fastest_angular_rate_deg_per_min']==45.0
    # Stationary sampled direction: zero path and rate, and no
    # seconds per degree is invented for a zero rate.
    r=app.pass_angular_speed([at(0,20,80),at(2,20,80)])
    assert r['angular_path_deg']==0.0
    assert r['fastest_angular_rate_deg_per_min']==0.0
    assert r['fastest_angular_seconds_per_degree'] is None
    # Symmetric climb and descent tie for fastest, earliest shown.
    r=app.pass_angular_speed([at(0,16,90),at(2,40,90),at(4,16,90)])
    assert r['fastest_angular_rate_deg_per_min']==12.0
    assert r['fastest_angular_tie_count']==2
    assert r['fastest_angular_segment_start']==at(0,0,0)[0].isoformat()
    assert 'tie for fastest' in r['angular_speed_verdict']

def test_pass_angular_speed_truncated_and_bad_input_unavailable():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,az): return (t0+timedelta(minutes=minutes),el,az)
    samples=[at(0,20,80),at(2,40,60),at(4,20,45)]
    # Truncated at a window edge: the unobserved part could add
    # path or hold a faster segment, so no observed only path
    # is claimed as the pass path.
    r=app.pass_angular_speed(samples,complete=False)
    assert r['angular_speed_available'] is False
    assert r['angular_path_deg'] is None
    assert 'truncated' in r['angular_speed_verdict']
    # Missing, single sample, unreadable, out of pass, zenith,
    # gapped and out of order input all return unavailable,
    # never raise.
    for bad in ([],None,'nope',[at(0,20,80)],
                [at(0,20,math.nan),at(2,40,60)],
                [at(0,math.inf,80),at(2,40,60)],
                [at(0,20,True),at(2,40,60)],
                [at(0,10,80),at(2,40,60)],
                [at(0,95,80),at(2,40,60)],
                [at(0,90,80),at(2,40,60)],
                [at(0,20,80),at(6,40,60)],
                [at(2,40,60),at(0,20,80)],
                [(t0,20),at(2,40,60)]):
        r=app.pass_angular_speed(bad)
        assert r['angular_speed_available'] is False
        assert r['angular_path_deg'] is None
        assert r['fastest_angular_rate_deg_per_min'] is None
        assert r['angular_speed_verdict'].startswith('unavailable, ')
        assert 'lower bounds' in r['angular_speed_note']

def test_track_passes_carry_angular_speed(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['angular_speed_available'] is True
    # The sampled path cannot be shorter than the direct first
    # to last separation (triangle inequality), and the fastest
    # segment rate is at least the average rate.
    assert p['angular_path_deg']>=p['angular_direct_separation_deg']-0.1
    assert p['fastest_angular_rate_deg_per_min']>=(
        p['angular_average_rate_deg_per_min']-0.01)
    assert p['angular_speed_sample_count']>=2
    assert 'sampled angular path' in p['angular_speed_verdict']
    assert 'lower bounds' in p['angular_speed_note']
    # Overhead for the whole synthetic window: truncated at both
    # edges, so angular speed stays unavailable in the pass dict
    # instead of claiming the observed part.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['angular_speed_available'] is False
    assert p['angular_path_deg'] is None
    assert 'truncated' in p['angular_speed_verdict']

def test_pass_culmination_symmetry_hand_checked():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Synthetic hand check. Brackets of 4 degrees around samples
    # 16, 40, 50, 44, 16 cross 10 degrees at minus 1 and plus 9
    # minutes. The parabola through 40, 50, 44 has second
    # difference minus 16 and vertex offset 0.5 times (40 minus
    # 44) over minus 16 = 0.125 steps, so culmination is 0.25
    # minutes after the 4 minute sample at 50.125 degrees. Rise
    # side 5.25 minutes, fall side 4.75, total 10.0, fall minus
    # rise minus 0.5, asymmetry 5.0 percent, peak fraction
    # 0.525, fall to rise ratio 0.90. Mirrored samples before
    # culmination: 16 degrees at 0 mirrors to 8.5 minutes where
    # interpolation gives 13, 40 at 2 mirrors to 6.5 giving 37,
    # 50 at 4 mirrors to 4.5 giving 48.5, differences 3, 3 and
    # 1.5, mean 2.5, max 3.0 across 3 pairs.
    r=app.pass_culmination_symmetry(
        at(-2,4),[at(0,16),at(2,40),at(4,50),at(6,44),at(8,16)],
        at(10,4))
    assert r['symmetry_available'] is True
    assert r['culmination_time']==(
        t0+timedelta(minutes=4,seconds=15)).isoformat()
    assert r['culmination_elevation_deg']==50.12
    assert r['culmination_refined'] is True
    assert r['culmination_peak_tie_count']==1
    assert r['symmetry_rise_minutes']==5.25
    assert r['symmetry_fall_minutes']==4.75
    assert r['symmetry_total_minutes']==10.0
    assert r['symmetry_fall_minus_rise_minutes']==-0.5
    assert r['symmetry_peak_fraction']==0.525
    assert r['symmetry_asymmetry_pct']==5.0
    assert r['symmetry_fall_to_rise_ratio']==0.9
    assert r['symmetry_mirror_pair_count']==3
    assert r['symmetry_mirror_mean_abs_difference_deg']==2.5
    assert r['symmetry_mirror_max_abs_difference_deg']==3.0
    assert r['symmetry_classification']=='nearly symmetric in time'
    assert r['symmetry_sample_count']==5
    assert 'peak at 52.5 percent' in r['symmetry_verdict']
    assert 'mirrored elevation differs by 2.5 degrees' in (
        r['symmetry_verdict'])
    assert 'does not mean symmetric range' in r['symmetry_note']
    assert 'TLE age can shift the whole pass' in r['symmetry_note']

def test_pass_culmination_symmetry_asymmetric_and_exact():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Synthetic longer rise. Samples 16, 30, 50, 16 between
    # brackets of 4 cross 10 degrees at minus 1 and plus 7. The
    # parabola through 30, 50, 16 peaks about 3.74 minutes in,
    # so the rise side is about 4.74 minutes and the fall side
    # about 3.26, asymmetry about 18.5 percent. Only the 30
    # degree sample mirrors inside the pass, to about 5.48
    # minutes where interpolation gives about 24.81 degrees, a
    # difference of about 5.19. The 16 degree sample mirrors
    # past the set crossing and is excluded, not extrapolated.
    r=app.pass_culmination_symmetry(
        at(-2,4),[at(0,16),at(2,30),at(4,50),at(6,16)],at(8,4))
    assert r['symmetry_rise_minutes']==4.74
    assert r['symmetry_fall_minutes']==3.26
    assert r['symmetry_asymmetry_pct']==18.5
    assert r['symmetry_classification']=='longer rise than fall'
    assert r['symmetry_mirror_pair_count']==1
    assert r['symmetry_mirror_mean_abs_difference_deg']==5.19
    # Mirror image pass: longer fall by the same amounts.
    r=app.pass_culmination_symmetry(
        at(-2,4),[at(0,16),at(2,50),at(4,30),at(6,16)],at(8,4))
    assert r['symmetry_rise_minutes']==3.26
    assert r['symmetry_fall_minutes']==4.74
    assert r['symmetry_classification']=='longer fall than rise'
    # Exactly symmetric synthetic pass: crossings at minus 1
    # and plus 9, culmination at 4, both sides 5.0 minutes,
    # mirrored elevations match exactly.
    r=app.pass_culmination_symmetry(
        at(-2,4),[at(0,16),at(2,40),at(4,50),at(6,40),at(8,16)],
        at(10,4))
    assert r['symmetry_rise_minutes']==5.0
    assert r['symmetry_fall_minutes']==5.0
    assert r['symmetry_asymmetry_pct']==0.0
    assert r['symmetry_peak_fraction']==0.5
    assert r['symmetry_fall_to_rise_ratio']==1.0
    assert r['symmetry_mirror_mean_abs_difference_deg']==0.0
    assert r['symmetry_mirror_pair_count']==2

def test_pass_culmination_symmetry_tie_single_irregular():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Tied peak samples at 2 and 4 minutes: culmination is the
    # midpoint at 3 minutes, flagged not refined, crossings at
    # minus 1 and plus 7 give two 4.0 minute sides, and the
    # mirrored samples match exactly.
    r=app.pass_culmination_symmetry(
        at(-2,4),[at(0,16),at(2,50),at(4,50),at(6,16)],at(8,4))
    assert r['culmination_peak_tie_count']==2
    assert r['culmination_refined'] is False
    assert r['culmination_time']==at(3,0)[0].isoformat()
    assert r['symmetry_rise_minutes']==4.0
    assert r['symmetry_fall_minutes']==4.0
    assert r['symmetry_mirror_mean_abs_difference_deg']==0.0
    # Single sample pass: crossings at minus 1 and plus 1,
    # culmination at the sample, symmetric timing but no mirror
    # pair exists, so no mirrored difference is invented.
    r=app.pass_culmination_symmetry(at(-2,4),[at(0,16)],at(2,4))
    assert r['symmetry_available'] is True
    assert r['symmetry_rise_minutes']==1.0
    assert r['symmetry_fall_minutes']==1.0
    assert r['symmetry_mirror_pair_count']==0
    assert r['symmetry_mirror_mean_abs_difference_deg'] is None
    assert 'no sampled mirror pair' in r['symmetry_verdict']
    # Irregular spacing around the peak: no parabola is fitted,
    # the highest sample at 3 minutes stands, crossings at
    # minus 1 and plus 6 give 4.0 against 3.0 minutes, and the
    # 16 degree sample mirrors to the set crossing at 10
    # degrees, a 6.0 degree difference.
    r=app.pass_culmination_symmetry(
        at(-2,4),[at(0,16),at(3,50),at(5,16)],at(7,4))
    assert r['culmination_refined'] is False
    assert r['culmination_time']==at(3,0)[0].isoformat()
    assert r['symmetry_rise_minutes']==4.0
    assert r['symmetry_fall_minutes']==3.0
    assert r['symmetry_asymmetry_pct']==14.3
    assert r['symmetry_mirror_mean_abs_difference_deg']==6.0

def test_pass_culmination_symmetry_truncated_and_bad_input():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    samples=[at(0,16),at(2,50),at(4,16)]
    # Truncated at either window edge, missing, unreadable, out
    # of pass, unbracketed, gapped and out of order input all
    # return unavailable, never raise and never split only the
    # observed part.
    cases=[(None,samples,at(6,4)),(at(-2,4),samples,None),
           (at(-2,4),[],at(6,4)),(at(-2,4),None,at(6,4)),
           (at(-2,4),'nope',at(6,4)),
           (at(-2,4),[at(0,math.nan),at(2,50)],at(6,4)),
           (at(-2,4),[at(0,True),at(2,50)],at(6,4)),
           (at(-2,4),[at(0,10),at(2,50)],at(6,4)),
           (at(-2,4),[at(0,95),at(2,50)],at(6,4)),
           (at(-2,20),samples,at(6,4)),
           (at(-2,4),samples,at(6,20)),
           (at(-2,4),[at(0,16),at(6,50)],at(8,4)),
           (at(-2,4),[at(2,50),at(0,16)],at(6,4)),
           (at(-2,4),[(t0,16,90),at(2,50)],at(6,4)),
           ('nope',samples,at(6,4))]
    for pre,bad,end in cases:
        r=app.pass_culmination_symmetry(pre,bad,end)
        assert r['symmetry_available'] is False
        assert r['symmetry_rise_minutes'] is None
        assert r['culmination_time'] is None
        assert r['symmetry_verdict'].startswith('unavailable, ')
        assert 'does not mean symmetric' in r['symmetry_note']
    r=app.pass_culmination_symmetry(
        at(-2,4),samples,at(6,4),threshold_deg=math.inf)
    assert r['symmetry_available'] is False

def test_track_passes_carry_culmination_symmetry(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['symmetry_available'] is True
    # Rise and fall sides add to the total, and the peak
    # fraction sits between the crossings.
    assert abs(p['symmetry_rise_minutes']
               +p['symmetry_fall_minutes']
               -p['symmetry_total_minutes'])<0.02
    assert 0<p['symmetry_peak_fraction']<1
    assert p['symmetry_classification'] in (
        'nearly symmetric in time','longer rise than fall',
        'longer fall than rise')
    assert 'culmination at' in p['symmetry_verdict']
    assert 'does not mean symmetric' in p['symmetry_note']
    # Overhead for the whole synthetic window: truncated at
    # both edges, so symmetry stays unavailable in the pass
    # dict instead of splitting the observed part.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['symmetry_available'] is False
    assert p['symmetry_rise_minutes'] is None
    assert 'truncated' in p['symmetry_verdict']

def test_pass_range_rate_profile_hand_checked():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,range_km):
        return (t0+timedelta(minutes=minutes),el,range_km)
    # Ranges 1800, 1200, 900, 1100, 1700 km on the 2 minute
    # grid: interval rates -600/120, -300/120, +200/120 and
    # +600/120, that is -5.0, -2.5, +1.67 and +5.0 km/s.
    # Mean absolute rate 14.17/4 is about 3.54 km/s, the sign
    # flips once at the 900 km closest sample at 4 minutes,
    # and the total range change is 1700 minus 1800, -100 km.
    r=app.pass_range_rate_profile(
        [at(0,16,1800),at(2,40,1200),at(4,50,900),
         at(6,40,1100),at(8,16,1700)])
    assert r['range_rate_available'] is True
    assert r['range_rate_min_km_s']==-5.0
    assert r['range_rate_min_interval_start']==at(0,0,0)[0].isoformat()
    assert r['range_rate_min_interval_end']==at(2,0,0)[0].isoformat()
    assert r['range_rate_min_tie_count']==1
    assert r['range_rate_max_km_s']==5.0
    assert r['range_rate_max_interval_start']==at(6,0,0)[0].isoformat()
    assert r['range_rate_max_interval_end']==at(8,0,0)[0].isoformat()
    assert r['range_rate_max_tie_count']==1
    assert r['range_rate_mean_abs_km_s']==3.54
    assert r['range_rate_sign_change_count']==1
    assert r['range_rate_single_approach_to_recession_flip'] is True
    assert r['range_rate_flip_start']==at(4,0,0)[0].isoformat()
    assert r['range_rate_flip_end']==at(4,0,0)[0].isoformat()
    assert r['range_rate_min_range_sample_time']==at(4,0,0)[0].isoformat()
    assert r['range_rate_total_range_change_km']==-100.0
    assert r['range_rate_first_sample_range_km']==1800.0
    assert r['range_rate_last_sample_range_km']==1700.0
    assert r['range_rate_duration_minutes']==8.0
    assert r['range_rate_interval_count']==4
    assert r['range_rate_sample_count']==5
    assert 'fastest sampled approach -5.0 km/s' in r['range_rate_verdict']
    assert 'fastest sampled recession +5.0 km/s' in r['range_rate_verdict']
    assert 'approach flips to recession once' in r['range_rate_verdict']
    assert 'smooth the true peak rate' in r['range_rate_note']
    assert 'do not replace the instantaneous doppler_estimate' in r['range_rate_note']
    assert 'TLE age can shift the whole pass' in r['range_rate_note']

def test_pass_range_rate_profile_no_flip_and_multiple_flips():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,range_km):
        return (t0+timedelta(minutes=minutes),30,range_km)
    # Still approaching at the last sample: rates -2.5 and
    # -2.5 km/s tie, no recession interval is invented, the
    # sign never flips, total change -600 km.
    r=app.pass_range_rate_profile([at(0,1800),at(2,1500),at(4,1200)])
    assert r['range_rate_min_km_s']==-2.5
    assert r['range_rate_max_km_s']==-2.5
    assert r['range_rate_min_tie_count']==2
    assert r['range_rate_max_tie_count']==2
    assert r['range_rate_mean_abs_km_s']==2.5
    assert r['range_rate_sign_change_count']==0
    assert r['range_rate_single_approach_to_recession_flip'] is False
    assert r['range_rate_flip_start'] is None
    assert r['range_rate_total_range_change_km']==-600.0
    assert 'no sampled recession interval' in r['range_rate_verdict']
    # Already receding at the first sample: rates +2.5 and
    # +5.0 km/s, no approach interval, total change +900 km.
    r=app.pass_range_rate_profile([at(0,900),at(2,1200),at(4,1800)])
    assert r['range_rate_min_km_s']==2.5
    assert r['range_rate_max_km_s']==5.0
    assert r['range_rate_sign_change_count']==0
    assert r['range_rate_total_range_change_km']==900.0
    assert 'no sampled approach interval' in r['range_rate_verdict']
    # Range bouncing down and up: rates -1.67, +1.67, -1.67,
    # +1.67 km/s change sign three times, so no single flip
    # is claimed even though the total change is zero.
    r=app.pass_range_rate_profile(
        [at(0,1000),at(2,800),at(4,1000),at(6,800),at(8,1000)])
    assert r['range_rate_min_km_s']==-1.67
    assert r['range_rate_max_km_s']==1.67
    assert r['range_rate_min_tie_count']==2
    assert r['range_rate_max_tie_count']==2
    assert r['range_rate_mean_abs_km_s']==1.67
    assert r['range_rate_sign_change_count']==3
    assert r['range_rate_single_approach_to_recession_flip'] is False
    assert r['range_rate_total_range_change_km']==0.0
    assert 'changes sign 3 times' in r['range_rate_verdict']

def test_pass_range_rate_profile_flat_minimum_and_irregular_spacing():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,range_km):
        return (t0+timedelta(minutes=minutes),30,range_km)
    # Flat minimum: rates -2.5, 0 and +2.5 km/s. The zero
    # interval is ignored for sign flips, so this is still
    # one approach to recession flip, bracketed by the tied
    # 900 km samples at 2 and 4 minutes. Mean absolute rate
    # is 5/3, about 1.67 km/s.
    r=app.pass_range_rate_profile(
        [at(0,1200),at(2,900),at(4,900),at(6,1200)])
    assert r['range_rate_mean_abs_km_s']==1.67
    assert r['range_rate_sign_change_count']==1
    assert r['range_rate_single_approach_to_recession_flip'] is True
    assert r['range_rate_flip_start']==at(2,0)[0].isoformat()
    assert r['range_rate_flip_end']==at(4,0)[0].isoformat()
    assert r['range_rate_min_range_sample_time']==at(2,0)[0].isoformat()
    assert 'flat stretch' in r['range_rate_verdict']
    # Irregular spacing divides by the real elapsed seconds,
    # not an assumed 120: -300 km in 60 s is -5.0 km/s, then
    # -300 km in 180 s is -1.67 km/s, mean absolute 3.33.
    r=app.pass_range_rate_profile([at(0,1800),at(1,1500),at(4,1200)])
    assert r['range_rate_min_km_s']==-5.0
    assert r['range_rate_min_interval_end']==at(1,0)[0].isoformat()
    assert r['range_rate_max_km_s']==-1.67
    assert r['range_rate_mean_abs_km_s']==3.33
    assert r['range_rate_duration_minutes']==4.0

def test_pass_range_rate_profile_truncated_and_bad_input_unavailable():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,range_km):
        return (t0+timedelta(minutes=minutes),el,range_km)
    samples=[at(0,16,1800),at(2,50,900),at(4,16,1800)]
    r=app.pass_range_rate_profile(samples,complete=False)
    assert r['range_rate_available'] is False
    assert r['range_rate_min_km_s'] is None
    assert r['range_rate_single_approach_to_recession_flip'] is None
    assert 'truncated' in r['range_rate_verdict']
    # Missing, unreadable, too few, out of pass, gapped, out
    # of order and mixed timezone input all return
    # unavailable and never raise.
    naive=(datetime(2026,1,1,0,2),50,900)
    cases=[None,[],'nope',[at(0,16,1800)],
           [at(0,16,1800),at(2,50,900)],
           [at(0,math.nan,1800),at(2,50,900),at(4,16,1800)],
           [at(0,16,math.inf),at(2,50,900),at(4,16,1800)],
           [at(0,True,1800),at(2,50,900),at(4,16,1800)],
           [at(0,10,1800),at(2,50,900),at(4,16,1800)],
           [at(0,95,1800),at(2,50,900),at(4,16,1800)],
           [at(0,16,0),at(2,50,900),at(4,16,1800)],
           [at(0,16,-5),at(2,50,900),at(4,16,1800)],
           [at(0,16,1800),at(6,50,900),at(8,16,1800)],
           [at(2,50,900),at(0,16,1800),at(4,16,1800)],
           [at(0,16,1800),at(0,50,900),at(4,16,1800)],
           [(t0,16),at(2,50,900),at(4,16,1800)],
           [('nope',16,1800),at(2,50,900),at(4,16,1800)],
           [at(0,16,1800),naive,at(4,16,1800)]]
    for bad in cases:
        r=app.pass_range_rate_profile(bad)
        assert r['range_rate_available'] is False
        assert r['range_rate_mean_abs_km_s'] is None
        assert r['range_rate_verdict'].startswith('unavailable, ')
        assert 'smooth the true peak rate' in r['range_rate_note']

def test_track_passes_carry_range_rate_profile(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['range_rate_available'] is True
    assert p['range_rate_min_km_s']<0<p['range_rate_max_km_s']
    assert p['range_rate_mean_abs_km_s']>0
    assert p['range_rate_single_approach_to_recession_flip'] is True
    assert p['range_rate_sample_count']>=3
    assert p['range_rate_interval_count']==p['range_rate_sample_count']-1
    assert 'sampled range rate profile' in p['range_rate_verdict']
    assert 'do not replace the instantaneous doppler_estimate' in p['range_rate_note']
    # The instantaneous Doppler estimates still sit beside
    # the sampled profile, unchanged.
    assert 'range_rate_km_s' in p['doppler_peak']
    # Overhead for the whole synthetic window: truncated at
    # both edges, so the profile stays unavailable in the
    # pass dict instead of profiling the observed part.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['range_rate_available'] is False
    assert p['range_rate_min_km_s'] is None
    assert 'truncated' in p['range_rate_verdict']

def test_pass_azimuth_continuity_audit_wrap_hand_checked():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,az): return (t0+timedelta(minutes=minutes),el,az)
    # Hand checked wrap case. Azimuths 350, 355, 10, 30, 50
    # degrees at 2 minute steps unwrap to 350, 355, 370, 390,
    # 410: steps plus 5, plus 15 across north, plus 20, plus
    # 20. Signed and gross travel are both plus 60 degrees,
    # absolute travel 60, one wrap crossing on the 355 to 10
    # step where raw subtraction jumps minus 345, no reversals,
    # largest step 20 degrees tied on the 4 to 6 and 6 to 8
    # minute steps with the earliest shown, mean absolute rate
    # 60 gross degrees over 8 actual minutes = 7.5 degrees per
    # minute, and all 4 retained steps agree with the overall
    # clockwise direction, a monotonic share of 1.0.
    r=app.pass_azimuth_continuity_audit(
        [at(0,16,350),at(2,40,355),at(4,50,10),at(6,44,30),
         at(8,16,50)])
    assert r['azimuth_continuity_available'] is True
    assert r['azimuth_continuity_sample_count']==5
    assert r['azimuth_continuity_step_count']==4
    assert r['azimuth_continuity_signed_travel_deg']==60.0
    assert r['azimuth_continuity_absolute_travel_deg']==60.0
    assert r['azimuth_continuity_gross_travel_deg']==60.0
    assert r['azimuth_continuity_direction']=='clockwise'
    assert r['azimuth_continuity_unwrapped_start_deg']==350.0
    assert r['azimuth_continuity_unwrapped_end_deg']==410.0
    assert r['azimuth_continuity_wrap_crossing_count']==1
    assert r['azimuth_continuity_reversal_count']==0
    assert r['azimuth_continuity_reversal_deadband_deg']==0.1
    assert r['azimuth_continuity_retained_step_count']==4
    assert r['azimuth_continuity_ignored_step_count']==0
    assert r['azimuth_continuity_largest_step_deg']==20.0
    assert r['azimuth_continuity_largest_step_signed_deg']==20.0
    assert r['azimuth_continuity_largest_step_start']==at(4,0,0)[0].isoformat()
    assert r['azimuth_continuity_largest_step_end']==at(6,0,0)[0].isoformat()
    assert r['azimuth_continuity_largest_step_start_azimuth_deg']==10.0
    assert r['azimuth_continuity_largest_step_end_azimuth_deg']==30.0
    assert r['azimuth_continuity_largest_step_tie_count']==2
    assert r['azimuth_continuity_mean_abs_rate_deg_per_min']==7.5
    assert r['azimuth_continuity_duration_minutes']==8.0
    assert r['azimuth_continuity_monotonic_agreeing_step_count']==4
    assert r['azimuth_continuity_monotonic_share']==1.0
    assert r['azimuth_continuity_monotonic_share_pct']==100.0
    assert '1 wrap crossing across north' in r['azimuth_continuity_verdict']
    assert 'normal geometry, not an error' in r['azimuth_continuity_note']
    assert 'ill defined near the zenith' in r['azimuth_continuity_note']
    assert 'smooths the true rate' in r['azimuth_continuity_note']

def test_pass_azimuth_continuity_audit_reversals_and_deadband():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,az): return (t0+timedelta(minutes=minutes),el,az)
    # Hand checked reversal and deadband case at irregular
    # times 0, 2, 4, 5, 7, 8 minutes. Azimuths 100, 110,
    # 110.1, 105, 105.08, 115 give steps plus 10, plus 0.1,
    # minus 5.1, plus 0.08, plus 9.92. Steps at or below the
    # 0.1 degree deadband are ignored, so the retained steps
    # are plus 10, minus 5.1 and plus 9.92: two reversals,
    # and the ignored steps neither count nor reset the
    # direction. Signed travel 115 minus 100 = plus 15, gross
    # 10 + 0.1 + 5.1 + 0.08 + 9.92 = 25.2 degrees, no wrap
    # crossings, largest step 10 degrees on the first step,
    # mean absolute rate 25.2 over the actual 8 minutes =
    # 3.15 degrees per minute, and 2 of 3 retained steps agree
    # with the overall clockwise direction, share 0.667.
    r=app.pass_azimuth_continuity_audit(
        [at(0,20,100),at(2,40,110),at(4,50,110.1),at(5,44,105),
         at(7,30,105.08),at(8,16,115)])
    assert r['azimuth_continuity_available'] is True
    assert r['azimuth_continuity_sample_count']==6
    assert r['azimuth_continuity_signed_travel_deg']==15.0
    assert r['azimuth_continuity_absolute_travel_deg']==15.0
    assert r['azimuth_continuity_gross_travel_deg']==25.2
    assert r['azimuth_continuity_wrap_crossing_count']==0
    assert r['azimuth_continuity_reversal_count']==2
    assert r['azimuth_continuity_retained_step_count']==3
    assert r['azimuth_continuity_ignored_step_count']==2
    assert r['azimuth_continuity_largest_step_deg']==10.0
    assert r['azimuth_continuity_largest_step_start']==at(0,0,0)[0].isoformat()
    assert r['azimuth_continuity_largest_step_end']==at(2,0,0)[0].isoformat()
    assert r['azimuth_continuity_largest_step_tie_count']==1
    assert r['azimuth_continuity_mean_abs_rate_deg_per_min']==3.15
    assert r['azimuth_continuity_duration_minutes']==8.0
    assert r['azimuth_continuity_monotonic_agreeing_step_count']==2
    assert r['azimuth_continuity_monotonic_share']==0.667
    assert r['azimuth_continuity_monotonic_share_pct']==66.7
    assert '2 direction reversals' in r['azimuth_continuity_verdict']
    assert 'artifacts near culmination' in r['azimuth_continuity_note']
    # Turns that cancel across north: 350 to 10 to 350 is
    # plus 20 then minus 20, signed travel zero but gross 40,
    # two wrap crossings, one reversal, mean absolute rate
    # 40 over 4 minutes = 10.0, and no monotonic share is
    # claimed because there is no overall direction.
    r=app.pass_azimuth_continuity_audit(
        [at(0,20,350),at(2,40,10),at(4,20,350)])
    assert r['azimuth_continuity_signed_travel_deg']==0.0
    assert r['azimuth_continuity_absolute_travel_deg']==0.0
    assert r['azimuth_continuity_gross_travel_deg']==40.0
    assert r['azimuth_continuity_direction']=='net zero'
    assert r['azimuth_continuity_wrap_crossing_count']==2
    assert r['azimuth_continuity_reversal_count']==1
    assert r['azimuth_continuity_mean_abs_rate_deg_per_min']==10.0
    assert r['azimuth_continuity_monotonic_share'] is None
    assert r['azimuth_continuity_monotonic_agreeing_step_count'] is None
    assert 'monotonic share not claimed' in r['azimuth_continuity_verdict']

def test_pass_azimuth_continuity_audit_truncated_and_bad_input():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,az): return (t0+timedelta(minutes=minutes),el,az)
    samples=[at(0,20,80),at(2,40,60),at(4,20,45)]
    # Truncated at a window edge: the unobserved part could
    # add travel, a wrap crossing or a reversal, so the
    # observed part is not audited as the whole pass.
    r=app.pass_azimuth_continuity_audit(samples,complete=False)
    assert r['azimuth_continuity_available'] is False
    assert r['azimuth_continuity_signed_travel_deg'] is None
    assert r['azimuth_continuity_wrap_crossing_count'] is None
    assert 'truncated' in r['azimuth_continuity_verdict']
    # Missing, single sample, unreadable, out of pass, zenith,
    # gapped, out of order, exactly 180 degree step and mixed
    # timezone input all return unavailable, never raise.
    naive=(datetime(2026,1,1,0,2),40,60)
    for bad in ([],
                None,
                'nope',
                [at(0,20,80)],
                [at(0,20,math.nan),at(2,40,60)],
                [at(0,math.inf,80),at(2,40,60)],
                [at(0,20,True),at(2,40,60)],
                [at(0,10,80),at(2,40,60)],
                [at(0,95,80),at(2,40,60)],
                [at(0,90,80),at(2,40,60)],
                [at(0,20,80),at(6,40,60)],
                [at(2,40,60),at(0,20,80)],
                [at(0,20,0),at(2,40,180)],
                [(t0,20),at(2,40,60)],
                [('nope',20,80),at(2,40,60)],
                [at(0,20,80),naive,at(4,20,45)]):
        r=app.pass_azimuth_continuity_audit(bad)
        assert r['azimuth_continuity_available'] is False
        assert r['azimuth_continuity_signed_travel_deg'] is None
        assert r['azimuth_continuity_largest_step_deg'] is None
        assert r['azimuth_continuity_monotonic_share'] is None
        assert r['azimuth_continuity_verdict'].startswith('unavailable, ')
        assert 'normal geometry, not an error' in r['azimuth_continuity_note']

def test_track_passes_carry_azimuth_continuity_audit(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['azimuth_continuity_available'] is True
    # The audit reads the same samples as the azimuth sweep,
    # so the counts agree and gross travel covers the signed
    # travel magnitude.
    assert p['azimuth_continuity_sample_count']==p['azimuth_sweep_sample_count']
    assert p['azimuth_continuity_step_count']==p['azimuth_continuity_sample_count']-1
    assert p['azimuth_continuity_gross_travel_deg']>=p['azimuth_continuity_absolute_travel_deg']-0.1
    assert p['azimuth_continuity_mean_abs_rate_deg_per_min']>=0
    assert 'azimuth continuity audit' in p['azimuth_continuity_verdict']
    assert 'normal geometry, not an error' in p['azimuth_continuity_note']
    # Overhead for the whole synthetic window: truncated at
    # both edges, so the audit stays unavailable in the pass
    # dict instead of auditing only the observed part.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['azimuth_continuity_available'] is False
    assert p['azimuth_continuity_signed_travel_deg'] is None
    assert 'truncated' in p['azimuth_continuity_verdict']

def test_pass_crossing_timing_sensitivity_hand_checked_equal():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked symmetric case. Rise bracket 4 to 16 degrees
    # over 2 minutes: slope plus 12 over 2 = plus 6 degrees per
    # minute, sensitivity 60 over 6 = 10.0 seconds per degree,
    # 1.0 seconds per 0.1 degree, crossing fraction
    # (10 minus 4) over 12 = 0.5. Set bracket 16 back to 4
    # degrees mirrors it: slope minus 6, 10.0 seconds per
    # degree, fraction (16 minus 10) over 12 = 0.5 measured
    # through the bracket. Equal sensitivity, ratio 1.0.
    r=app.pass_crossing_timing_sensitivity(
        at(-2,4),
        [at(0,16),at(2,40),at(4,50),at(6,44),at(8,16)],
        at(10,4))
    assert r['crossing_timing_available'] is True
    assert r['crossing_timing_threshold_deg']==10.0
    assert r['crossing_timing_rise_slope_deg_per_min']==6.0
    assert r['crossing_timing_set_slope_deg_per_min']==-6.0
    assert r['crossing_timing_rise_seconds_per_degree']==10.0
    assert r['crossing_timing_set_seconds_per_degree']==10.0
    assert r['crossing_timing_rise_seconds_per_tenth_degree']==1.0
    assert r['crossing_timing_set_seconds_per_tenth_degree']==1.0
    assert r['crossing_timing_rise_bracket_minutes']==2.0
    assert r['crossing_timing_set_bracket_minutes']==2.0
    assert r['crossing_timing_rise_crossing_fraction']==0.5
    assert r['crossing_timing_set_crossing_fraction']==0.5
    assert r['crossing_timing_more_sensitive_crossing']=='equal'
    assert r['crossing_timing_sensitivity_ratio']==1.0
    assert r['crossing_timing_worst_seconds_per_degree']==10.0
    assert r['crossing_timing_best_seconds_per_degree']==10.0
    assert 'equally sensitive' in r['crossing_timing_verdict']
    assert 'not an error estimate' in r['crossing_timing_note']
    assert 'TLE age can shift the whole pass' in r['crossing_timing_note']

def test_pass_crossing_timing_sensitivity_shallow_and_irregular():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked shallow rise, steep set. Rise bracket 7 to
    # 13 degrees over 2 minutes: slope plus 3 degrees per
    # minute, 60 over 3 = 20.0 seconds per degree, 2.0 per
    # 0.1 degree, fraction (10 minus 7) over 6 = 0.5. Set
    # bracket 16 to minus 8 degrees over 2 minutes: slope
    # minus 12, 60 over 12 = 5.0 seconds per degree, fraction
    # (16 minus 10) over 24 = 0.25. The rise crossing is more
    # sensitive by a ratio of 20 over 5 = 4.0.
    r=app.pass_crossing_timing_sensitivity(
        at(-2,7),[at(0,13),at(2,40),at(4,16)],at(6,-8))
    assert r['crossing_timing_available'] is True
    assert r['crossing_timing_rise_slope_deg_per_min']==3.0
    assert r['crossing_timing_set_slope_deg_per_min']==-12.0
    assert r['crossing_timing_rise_seconds_per_degree']==20.0
    assert r['crossing_timing_set_seconds_per_degree']==5.0
    assert r['crossing_timing_rise_seconds_per_tenth_degree']==2.0
    assert r['crossing_timing_set_seconds_per_tenth_degree']==0.5
    assert r['crossing_timing_rise_crossing_fraction']==0.5
    assert r['crossing_timing_set_crossing_fraction']==0.25
    assert r['crossing_timing_more_sensitive_crossing']=='rise'
    assert r['crossing_timing_sensitivity_ratio']==4.0
    assert r['crossing_timing_worst_seconds_per_degree']==20.0
    assert r['crossing_timing_best_seconds_per_degree']==5.0
    assert 'rise crossing is more sensitive' in r['crossing_timing_verdict']
    # Irregular brackets divide by real elapsed minutes. Rise
    # bracket 1 to 13 degrees over 1 minute: slope plus 12,
    # 5.0 seconds per degree, fraction 9 over 12 = 0.75. Set
    # bracket 30 to 4 degrees over 3 minutes: slope minus
    # 26 over 3 = minus 8.67 degrees per minute, 60 over
    # 8.6667 = 6.92 seconds per degree, fraction 20 over 26
    # = 0.769. The set crossing is more sensitive, ratio
    # 6.9231 over 5 = 1.38.
    r=app.pass_crossing_timing_sensitivity(
        at(-1,1),[at(0,13),at(2,30)],at(5,4))
    assert r['crossing_timing_rise_slope_deg_per_min']==12.0
    assert r['crossing_timing_set_slope_deg_per_min']==-8.67
    assert r['crossing_timing_rise_seconds_per_degree']==5.0
    assert r['crossing_timing_set_seconds_per_degree']==6.92
    assert r['crossing_timing_rise_bracket_minutes']==1.0
    assert r['crossing_timing_set_bracket_minutes']==3.0
    assert r['crossing_timing_rise_crossing_fraction']==0.75
    assert r['crossing_timing_set_crossing_fraction']==0.769
    assert r['crossing_timing_more_sensitive_crossing']=='set'
    assert r['crossing_timing_sensitivity_ratio']==1.38

def test_pass_crossing_timing_sensitivity_truncated_and_bad_input():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    samples=[at(0,16),at(2,40),at(4,16)]
    # Truncated at either window edge: one crossing has no
    # bracket, so the other crossing is not rated alone.
    for pre,end in ((None,at(6,4)),(at(-2,4),None),(None,None)):
        r=app.pass_crossing_timing_sensitivity(pre,samples,end)
        assert r['crossing_timing_available'] is False
        assert r['crossing_timing_rise_seconds_per_degree'] is None
        assert r['crossing_timing_more_sensitive_crossing'] is None
        assert 'truncated' in r['crossing_timing_verdict']
    # Missing, unreadable, unbracketed, out of pass, gapped,
    # out of order, bad threshold and mixed timezone input all
    # return unavailable, never raise.
    naive=(datetime(2026,1,1,0,2),40)
    cases=[(at(-2,4),[],at(6,4)),
           (at(-2,4),None,at(6,4)),
           (at(-2,4),'nope',at(6,4)),
           (at(-2,4),[at(0,math.nan),at(2,40)],at(6,4)),
           (at(-2,math.inf),samples,at(6,4)),
           (at(-2,4),[at(0,True),at(2,40)],at(6,4)),
           (at(-2,12),samples,at(6,4)),
           (at(-2,4),samples,at(6,12)),
           (at(-2,4),[at(0,10),at(2,40)],at(6,4)),
           (at(-2,4),[at(0,95),at(2,40)],at(6,4)),
           (at(-2,4),[at(0,16),at(6,40)],at(8,4)),
           (at(-2,4),[at(2,40),at(0,16)],at(6,4)),
           (at(0,4),samples,at(6,4)),
           ((t0,4,9),samples,at(6,4)),
           (('nope',4),samples,at(6,4)),
           (at(-2,4),[at(0,16),naive,at(4,16)],at(6,4))]
    for pre,bad,end in cases:
        r=app.pass_crossing_timing_sensitivity(pre,bad,end)
        assert r['crossing_timing_available'] is False
        assert r['crossing_timing_rise_slope_deg_per_min'] is None
        assert r['crossing_timing_sensitivity_ratio'] is None
        assert r['crossing_timing_verdict'].startswith('unavailable, ')
        assert 'not an error estimate' in r['crossing_timing_note']
    for bad_threshold in (math.nan,True,'10',-1,90):
        r=app.pass_crossing_timing_sensitivity(
            at(-2,4),samples,at(6,4),threshold_deg=bad_threshold)
        assert r['crossing_timing_available'] is False

def test_track_passes_carry_crossing_timing_sensitivity(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['crossing_timing_available'] is True
    # Rise slope climbs through the threshold and set slope
    # falls through it, and the sensitivity ordering is sane.
    assert p['crossing_timing_rise_slope_deg_per_min']>0
    assert p['crossing_timing_set_slope_deg_per_min']<0
    assert p['crossing_timing_worst_seconds_per_degree']>=p['crossing_timing_best_seconds_per_degree']
    assert p['crossing_timing_sensitivity_ratio']>=1.0
    assert p['crossing_timing_more_sensitive_crossing'] in ('rise','set','equal')
    assert 'crossing timing sensitivity' in p['crossing_timing_verdict']
    assert 'not an error estimate' in p['crossing_timing_note']
    # Overhead for the whole synthetic window: truncated at
    # both edges, so no crossing is rated in the pass dict.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['crossing_timing_available'] is False
    assert p['crossing_timing_rise_seconds_per_degree'] is None
    assert 'truncated' in p['crossing_timing_verdict']

def test_pass_elevation_profile_shape_hand_checked_pointed():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked triangular profile. Brackets at 0 degrees,
    # samples 20, 40, 60, 40, 20 degrees at 2 minute steps, so
    # every segment slopes 10 degrees per minute. The pass
    # above 10 degrees runs from minute minus 1 to minute 9,
    # duration 10 minutes. Peak 60 degrees: 50 percent is
    # 30 degrees, crossed at minutes 1 and 7, so 6 minutes,
    # fraction 0.60. 75 percent is 45 degrees, crossed at
    # 2.5 and 5.5, so 3 minutes, fraction 0.30. 90 percent is
    # 54 degrees, crossed at 3.4 and 4.6, so 1.2 minutes,
    # fraction 0.12, culmination flatness 0.12, pointed.
    r=app.pass_elevation_profile_shape(
        at(-2,0),
        [at(0,20),at(2,40),at(4,60),at(6,40),at(8,20)],
        at(10,0))
    assert r['profile_shape_available'] is True
    assert r['profile_shape_threshold_deg']==10.0
    assert r['profile_shape_peak_elevation_deg']==60.0
    assert r['profile_shape_peak_sample_time']==at(4,60)[0].isoformat()
    assert r['profile_shape_pass_duration_minutes']==10.0
    assert r['profile_shape_level_50pct_deg']==30.0
    assert r['profile_shape_level_75pct_deg']==45.0
    assert r['profile_shape_level_90pct_deg']==54.0
    assert r['profile_shape_minutes_above_50pct_peak']==6.0
    assert r['profile_shape_minutes_above_75pct_peak']==3.0
    assert r['profile_shape_minutes_above_90pct_peak']==1.2
    assert r['profile_shape_fraction_above_50pct_peak']==0.6
    assert r['profile_shape_fraction_above_75pct_peak']==0.3
    assert r['profile_shape_fraction_above_90pct_peak']==0.12
    assert r['profile_shape_culmination_flatness']==0.12
    assert r['profile_shape_label']=='pointed'
    assert r['profile_shape_level_50pct_clipped'] is False
    assert r['profile_shape_sample_count']==5
    assert 'pointed' in r['profile_shape_verdict']
    assert 'not the refined peak' in r['profile_shape_note']
    assert 'not visibility or pass quality' in r['profile_shape_note']

def test_pass_elevation_profile_shape_plateau_and_low_peak():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked plateau. Brackets at 0 degrees, samples
    # 20, 40, 40, 40, 20 degrees: pass above 10 degrees from
    # minute minus 1 to 9, duration 10 minutes. Peak 40: the
    # 50 percent level 20 degrees is held from minute 0 to 8,
    # 8 minutes, fraction 0.80. 75 percent is 30 degrees,
    # crossed at 1 and 7, 6 minutes, fraction 0.60. 90
    # percent is 36 degrees, crossed at 1.6 and 6.4, 4.8
    # minutes, fraction 0.48, broad topped.
    r=app.pass_elevation_profile_shape(
        at(-2,0),
        [at(0,20),at(2,40),at(4,40),at(6,40),at(8,20)],
        at(10,0))
    assert r['profile_shape_available'] is True
    assert r['profile_shape_pass_duration_minutes']==10.0
    assert r['profile_shape_minutes_above_50pct_peak']==8.0
    assert r['profile_shape_minutes_above_75pct_peak']==6.0
    assert r['profile_shape_minutes_above_90pct_peak']==4.8
    assert r['profile_shape_fraction_above_50pct_peak']==0.8
    assert r['profile_shape_fraction_above_75pct_peak']==0.6
    assert r['profile_shape_fraction_above_90pct_peak']==0.48
    assert r['profile_shape_culmination_flatness']==0.48
    assert r['profile_shape_label']=='broad topped'
    # Low peak clipping. Brackets at 4 degrees, samples 12,
    # 16, 12 degrees: pass above 10 degrees from minute
    # minus 0.5 to 4.5, duration 5 minutes. Peak 16: 50
    # percent is 8 degrees, below the threshold, so it clips
    # to the whole pass, 5 minutes, fraction 1.0, and says
    # nothing about shape. 75 percent is 12 degrees, held
    # minute 0 to 4, fraction 0.80. 90 percent is 14.4
    # degrees, crossed at 1.2 and 2.8, 1.6 minutes, fraction
    # 0.32, rounded.
    r=app.pass_elevation_profile_shape(
        at(-2,4),[at(0,12),at(2,16),at(4,12)],at(6,4))
    assert r['profile_shape_available'] is True
    assert r['profile_shape_peak_elevation_deg']==16.0
    assert r['profile_shape_pass_duration_minutes']==5.0
    assert r['profile_shape_level_50pct_deg']==8.0
    assert r['profile_shape_level_50pct_clipped'] is True
    assert r['profile_shape_minutes_above_50pct_peak']==5.0
    assert r['profile_shape_fraction_above_50pct_peak']==1.0
    assert r['profile_shape_fraction_above_75pct_peak']==0.8
    assert r['profile_shape_minutes_above_90pct_peak']==1.6
    assert r['profile_shape_fraction_above_90pct_peak']==0.32
    assert r['profile_shape_label']=='rounded'
    assert 'clipped to the pass itself' in r['profile_shape_verdict']

def test_pass_elevation_profile_shape_truncated_and_bad_input():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    samples=[at(0,20),at(2,40),at(4,20)]
    # Truncated at either window edge: an unobserved side
    # could hold the real peak, so no shape is claimed.
    for pre,end in ((None,at(6,4)),(at(-2,4),None),(None,None)):
        r=app.pass_elevation_profile_shape(pre,samples,end)
        assert r['profile_shape_available'] is False
        assert r['profile_shape_fraction_above_90pct_peak'] is None
        assert r['profile_shape_label'] is None
        assert 'truncated' in r['profile_shape_verdict']
    # Missing, unreadable, unbracketed, out of pass, gapped,
    # out of order, bad threshold and mixed timezone input
    # all return unavailable, never raise.
    naive=(datetime(2026,1,1,0,2),40)
    cases=[(at(-2,4),[],at(6,4)),
           (at(-2,4),None,at(6,4)),
           (at(-2,4),'nope',at(6,4)),
           (at(-2,4),[at(0,math.nan),at(2,40)],at(6,4)),
           (at(-2,math.inf),samples,at(6,4)),
           (at(-2,4),[at(0,True),at(2,40)],at(6,4)),
           (at(-2,12),samples,at(6,4)),
           (at(-2,4),samples,at(6,12)),
           (at(-2,4),[at(0,10),at(2,40)],at(6,4)),
           (at(-2,4),[at(0,95),at(2,40)],at(6,4)),
           (at(-2,4),[at(0,20),at(6,40)],at(8,4)),
           (at(-2,4),[at(2,40),at(0,20)],at(6,4)),
           (at(0,4),samples,at(6,4)),
           ((t0,4,9),samples,at(6,4)),
           (('nope',4),samples,at(6,4)),
           (at(-2,4),[at(0,20),naive,at(4,20)],at(6,4))]
    for pre,bad,end in cases:
        r=app.pass_elevation_profile_shape(pre,bad,end)
        assert r['profile_shape_available'] is False
        assert r['profile_shape_peak_elevation_deg'] is None
        assert r['profile_shape_culmination_flatness'] is None
        assert r['profile_shape_verdict'].startswith('unavailable, ')
        assert 'not the refined peak' in r['profile_shape_note']
    for bad_threshold in (math.nan,True,'10',-1,90):
        r=app.pass_elevation_profile_shape(
            at(-2,4),samples,at(6,4),threshold_deg=bad_threshold)
        assert r['profile_shape_available'] is False

def test_track_passes_carry_elevation_profile_shape(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['profile_shape_available'] is True
    # Higher levels hold a smaller share of the pass, every
    # fraction sits between 0 and 1, and flatness is the
    # 90 percent fraction.
    assert 0<p['profile_shape_fraction_above_90pct_peak']<=p['profile_shape_fraction_above_75pct_peak']<=p['profile_shape_fraction_above_50pct_peak']<=1.0
    assert p['profile_shape_culmination_flatness']==p['profile_shape_fraction_above_90pct_peak']
    assert p['profile_shape_label'] in ('broad topped','rounded','pointed')
    assert p['profile_shape_minutes_above_90pct_peak']<=p['profile_shape_pass_duration_minutes']
    assert 'elevation profile shape' in p['profile_shape_verdict']
    assert 'not visibility or pass quality' in p['profile_shape_note']
    # Overhead for the whole synthetic window: truncated at
    # both edges, so no shape is claimed in the pass dict.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['profile_shape_available'] is False
    assert p['profile_shape_fraction_above_90pct_peak'] is None
    assert 'truncated' in p['profile_shape_verdict']

def test_pass_free_space_path_loss_hand_checked():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,range_km):
        return (t0+timedelta(minutes=minutes),el,range_km)
    # Hand checked synthetic case at the default 145.8 MHz.
    # Wavelength is c over f, about 2.056 m. Loss is 20 log10
    # of 4 pi range over wavelength: 420 km gives about
    # 128.19 dB, each doubling of range adds 20 log10(2),
    # about 6.02 dB, so 840 km is about 134.21 dB and
    # 1680 km about 140.23 dB. Swing 12.04 dB, and the
    # weakest to strongest power ratio is 10 to the 1.204,
    # exactly 16, the squared range ratio (1680 over 420
    # squared). Rise and set samples both sit 12.04 dB
    # above the minimum, maximum tied on the two end
    # samples, earliest reported.
    r=app.pass_free_space_path_loss(
        [at(0,16,1680),at(2,40,840),at(4,50,420),
         at(6,44,840),at(8,16,1680)])
    assert r['path_loss_available'] is True
    assert r['path_loss_downlink_mhz']==145.8
    assert r['path_loss_wavelength_m']==2.056
    assert r['path_loss_minimum_db']==128.19
    assert r['path_loss_minimum_range_km']==420.0
    assert r['path_loss_minimum_time']==at(4,50,420)[0].isoformat()
    assert r['path_loss_maximum_db']==140.23
    assert r['path_loss_maximum_range_km']==1680.0
    assert r['path_loss_maximum_time']==at(0,16,1680)[0].isoformat()
    assert r['path_loss_swing_db']==12.04
    assert r['path_loss_rise_sample_db']==140.23
    assert r['path_loss_set_sample_db']==140.23
    assert r['path_loss_rise_excess_db']==12.04
    assert r['path_loss_set_excess_db']==12.04
    assert r['path_loss_weakest_to_strongest_power_ratio']==16.0
    assert r['path_loss_minimum_tie_count']==1
    assert r['path_loss_maximum_tie_count']==2
    assert r['path_loss_sample_count']==5
    assert 'free space path loss at 145.8 MHz' in r['path_loss_verdict']
    assert 'not a received signal strength' in r['path_loss_note']
    assert 'understates' in r['path_loss_note']

def test_pass_free_space_path_loss_frequency_and_asymmetric():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,range_km):
        return (t0+timedelta(minutes=minutes),el,range_km)
    samples=[at(0,16,1800),at(2,40,900),at(4,50,620),
             at(6,44,580),at(8,16,1700)]
    # Hand checked: at 145.8 MHz the closest sample, 580 km,
    # is about 130.99 dB and the farthest, 1800 km at rise,
    # about 140.83 dB, swing 9.84 dB, power ratio about
    # 9.63, the squared range ratio (1800 over 580 squared).
    # Set sample 1700 km is about 140.33 dB, 9.34 dB above
    # the minimum, so the ends are not symmetric.
    r=app.pass_free_space_path_loss(samples)
    assert r['path_loss_minimum_db']==130.99
    assert r['path_loss_minimum_range_km']==580.0
    assert r['path_loss_maximum_db']==140.83
    assert r['path_loss_maximum_range_km']==1800.0
    assert r['path_loss_swing_db']==9.84
    assert r['path_loss_weakest_to_strongest_power_ratio']==9.63
    assert r['path_loss_rise_excess_db']==9.84
    assert r['path_loss_set_sample_db']==140.33
    assert r['path_loss_set_excess_db']==9.34
    # Doubling the frequency halves the wavelength and adds
    # 20 log10(2), about 6.02 dB, to every loss, while the
    # swing and power ratio, set by range alone, do not move.
    r2=app.pass_free_space_path_loss(samples,downlink_mhz=291.6)
    assert r2['path_loss_wavelength_m']==1.028
    assert r2['path_loss_minimum_db']==137.01
    assert r2['path_loss_maximum_db']==146.85
    assert r2['path_loss_swing_db']==r['path_loss_swing_db']
    assert (r2['path_loss_weakest_to_strongest_power_ratio']
            ==r['path_loss_weakest_to_strongest_power_ratio'])
    # A single sample reports its one loss with a sampled
    # swing of zero, flagged as saying nothing about the
    # true swing, never dressed up as a flat pass.
    r3=app.pass_free_space_path_loss([at(0,50,420)])
    assert r3['path_loss_available'] is True
    assert r3['path_loss_minimum_db']==128.19
    assert r3['path_loss_maximum_db']==128.19
    assert r3['path_loss_swing_db']==0.0
    assert r3['path_loss_weakest_to_strongest_power_ratio']==1.0
    assert 'single sample' in r3['path_loss_verdict']

def test_pass_free_space_path_loss_truncated_and_bad_input():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,range_km):
        return (t0+timedelta(minutes=minutes),el,range_km)
    samples=[at(0,20,1500),at(2,40,700),at(4,20,1500)]
    # Truncated at either window edge: an unobserved part
    # could hold a weaker or stronger point.
    r=app.pass_free_space_path_loss(samples,complete=False)
    assert r['path_loss_available'] is False
    assert r['path_loss_swing_db'] is None
    assert r['path_loss_minimum_db'] is None
    assert 'truncated' in r['path_loss_verdict']
    # Missing, unreadable, out of pass, nonpositive range,
    # gapped, out of order and mixed timezone input all
    # return unavailable, never raise.
    naive=(datetime(2026,1,1,0,2),40,700)
    cases=[[],None,'nope',
           [at(0,math.nan,1500),at(2,40,700)],
           [at(0,20,math.inf),at(2,40,700)],
           [at(0,True,1500),at(2,40,700)],
           [at(0,20,True),at(2,40,700)],
           [at(0,10,1500),at(2,40,700)],
           [at(0,95,1500),at(2,40,700)],
           [at(0,20,0),at(2,40,700)],
           [at(0,20,-5),at(2,40,700)],
           [at(0,20,1500),at(6,40,700)],
           [at(2,40,700),at(0,20,1500)],
           [at(0,20,1500),at(0,40,700)],
           [(t0,20),at(2,40,700)],
           [('nope',20,1500),at(2,40,700)],
           [at(0,20,1500),naive,at(4,20,1500)]]
    for bad in cases:
        r=app.pass_free_space_path_loss(bad)
        assert r['path_loss_available'] is False
        assert r['path_loss_minimum_db'] is None
        assert r['path_loss_swing_db'] is None
        assert r['path_loss_verdict'].startswith('unavailable, ')
        assert 'not a received signal strength' in r['path_loss_note']
    for bad_frequency in (math.nan,math.inf,True,'145.8',0,0.5,10001):
        r=app.pass_free_space_path_loss(
            samples,downlink_mhz=bad_frequency)
        assert r['path_loss_available'] is False
        assert r['path_loss_downlink_mhz'] is None

def test_track_passes_carry_free_space_path_loss(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['path_loss_available'] is True
    assert p['path_loss_downlink_mhz']==145.8
    # Minimum loss sits at the sampled closest range, the
    # swing is the maximum minus the minimum, the power
    # ratio is at least 1, and the ends sit at or above
    # the minimum.
    assert p['path_loss_minimum_range_km']==p['sampled_closest_range_km']
    assert p['path_loss_swing_db']>=0
    assert p['path_loss_weakest_to_strongest_power_ratio']>=1.0
    assert p['path_loss_rise_excess_db']>=0
    assert p['path_loss_set_excess_db']>=0
    assert 'free space path loss' in p['path_loss_verdict']
    assert 'not a received signal strength' in p['path_loss_note']
    # Overhead for the whole synthetic window: truncated at
    # both edges, so no path loss swing is claimed.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['path_loss_available'] is False
    assert p['path_loss_swing_db'] is None
    assert 'truncated' in p['path_loss_verdict']

def test_pass_air_mass_hand_checked():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Hand checked with the Kasten and Young (1989) fit,
    # air mass = 1 / (cos z + 0.50572 (96.07995 - z)^-1.6364)
    # with z = 90 - elevation in degrees. Elevations 16, 40,
    # 50, 44, 16 degrees give about 3.586, 1.553, 1.304,
    # 1.438, 3.586. Ratio 3.586 / 1.304 is about 2.750.
    # Trapezoid mean over the 8 minute sampled span:
    # segment averages about 2.570, 1.429, 1.371, 2.512,
    # mean of those about 1.970, below the plain sample
    # average because the high end samples carry half
    # weight. Maximum tied on the two end samples,
    # earliest reported.
    r=app.pass_air_mass(
        [at(0,16),at(2,40),at(4,50),at(6,44),at(8,16)])
    assert r['air_mass_available'] is True
    assert r['air_mass_rise_sample']==3.586
    assert r['air_mass_set_sample']==3.586
    assert r['air_mass_minimum']==1.304
    assert r['air_mass_minimum_elevation_deg']==50.0
    assert r['air_mass_minimum_time']==at(4,50)[0].isoformat()
    assert r['air_mass_maximum']==3.586
    assert r['air_mass_maximum_elevation_deg']==16.0
    assert r['air_mass_maximum_time']==at(0,16)[0].isoformat()
    assert r['air_mass_maximum_to_minimum_ratio']==2.75
    assert r['air_mass_time_weighted_mean']==1.97
    assert r['air_mass_minimum_tie_count']==1
    assert r['air_mass_maximum_tie_count']==2
    assert r['air_mass_sample_count']==5
    assert 'relative air mass' in r['air_mass_verdict']
    assert 'not an extinction' in r['air_mass_note']
    assert 'understates' in r['air_mass_note']

def test_pass_air_mass_reference_points_and_asymmetric():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    # Reference points for the same fit: overhead is about
    # 1.000, 30 degrees elevation about 1.994 (the familiar
    # air mass 2 near 30 degrees), and a single sample
    # reports its one value with a sampled ratio of one,
    # flagged as saying nothing about the true ratio.
    r=app.pass_air_mass([at(0,90)])
    assert r['air_mass_minimum']==1.0
    assert r['air_mass_maximum_to_minimum_ratio']==1.0
    assert r['air_mass_time_weighted_mean']==1.0
    assert 'single sample' in r['air_mass_verdict']
    r=app.pass_air_mass([at(0,30),at(2,30)])
    assert r['air_mass_minimum']==1.994
    assert r['air_mass_time_weighted_mean']==1.994
    # Asymmetric hand check: elevations 20, 60, 30 degrees
    # give about 2.903, 1.154, 1.994, ratio about 2.516,
    # trapezoid mean over 4 minutes about 1.801. The rise
    # sample is the maximum, the set sample is neither.
    r=app.pass_air_mass([at(0,20),at(2,60),at(4,30)])
    assert r['air_mass_rise_sample']==2.903
    assert r['air_mass_set_sample']==1.994
    assert r['air_mass_minimum']==1.154
    assert r['air_mass_maximum']==2.903
    assert r['air_mass_maximum_to_minimum_ratio']==2.516
    assert r['air_mass_time_weighted_mean']==1.801
    # Irregular spacing weights by real elapsed minutes:
    # the same elevations at 0, 1 and 4 minutes give a
    # trapezoid mean of about 1.688, pulled toward the
    # longer second segment.
    r=app.pass_air_mass([at(0,20),at(1,60),at(4,30)])
    assert r['air_mass_time_weighted_mean']==1.688

def test_pass_air_mass_truncated_and_bad_input():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el): return (t0+timedelta(minutes=minutes),el)
    samples=[at(0,20),at(2,40),at(4,20)]
    # Truncated at either window edge: an unobserved part
    # could hold a lower or higher point.
    r=app.pass_air_mass(samples,complete=False)
    assert r['air_mass_available'] is False
    assert r['air_mass_minimum'] is None
    assert r['air_mass_maximum_to_minimum_ratio'] is None
    assert 'truncated' in r['air_mass_verdict']
    # Missing, unreadable, out of pass, gapped, out of
    # order and mixed timezone input all return
    # unavailable, never raise.
    naive=(datetime(2026,1,1,0,2),40)
    cases=[[],None,'nope',
           [at(0,math.nan),at(2,40)],
           [at(0,math.inf),at(2,40)],
           [at(0,True),at(2,40)],
           [at(0,10),at(2,40)],
           [at(0,95),at(2,40)],
           [at(0,20),at(6,40)],
           [at(2,40),at(0,20)],
           [at(0,20),at(0,40)],
           [(t0,20,9),at(2,40)],
           [('nope',20),at(2,40)],
           [at(0,20),naive,at(4,20)]]
    for bad in cases:
        r=app.pass_air_mass(bad)
        assert r['air_mass_available'] is False
        assert r['air_mass_minimum'] is None
        assert r['air_mass_time_weighted_mean'] is None
        assert r['air_mass_verdict'].startswith('unavailable, ')
        assert 'not an extinction' in r['air_mass_note']

def test_track_passes_carry_air_mass(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['air_mass_available'] is True
    # Air mass falls as elevation rises, so the minimum
    # sits at the highest sampled elevation, the ratio is
    # at least 1, and the mean sits between the extremes.
    assert p['air_mass_minimum_elevation_deg']==round(p['max_elevation_deg'],1) or p['air_mass_minimum']<=p['air_mass_time_weighted_mean']<=p['air_mass_maximum']
    assert p['air_mass_maximum_to_minimum_ratio']>=1.0
    assert p['air_mass_minimum']<=p['air_mass_time_weighted_mean']<=p['air_mass_maximum']
    assert p['air_mass_rise_sample']>=p['air_mass_minimum']
    assert p['air_mass_set_sample']>=p['air_mass_minimum']
    assert 'relative air mass' in p['air_mass_verdict']
    assert 'not an extinction' in p['air_mass_note']
    # Overhead for the whole synthetic window: truncated at
    # both edges, so no air mass ratio is claimed.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['air_mass_available'] is False
    assert p['air_mass_maximum_to_minimum_ratio'] is None
    assert 'truncated' in p['air_mass_verdict']

def test_pass_doppler_profile_hand_checked():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,range_km):
        return (t0+timedelta(minutes=minutes),el,range_km)
    # Hand checked: shift kHz = -frequency MHz * 1000 *
    # range rate km/s / 299792.458. Ranges 1800, 1200, 900,
    # 1100, 1700 km on the 2 minute grid give rates -5.0,
    # -2.5, +1.67, +5.0 km/s. At 145.8 MHz the factor is
    # 145800 / 299792.458, about 0.48634 kHz per km/s, so
    # shifts are about +2.43, +1.22, -0.81, -2.43 kHz.
    # Swing 2.43 - (-2.43) is about 4.86 kHz, mean absolute
    # shift about 1.72 kHz, received extremes about
    # 145.80243 and 145.79757 MHz, one zero crossing at the
    # 900 km closest sample at minute 4.
    r=app.pass_doppler_profile(
        [at(0,16,1800),at(2,40,1200),at(4,50,900),
         at(6,44,1100),at(8,16,1700)])
    assert r['doppler_profile_available'] is True
    assert r['doppler_profile_downlink_mhz']==145.8
    assert r['doppler_profile_first_interval_shift_khz']==2.43
    assert r['doppler_profile_last_interval_shift_khz']==-2.43
    assert r['doppler_profile_maximum_shift_khz']==2.43
    assert r['doppler_profile_maximum_range_rate_km_s']==-5.0
    assert r['doppler_profile_maximum_interval_start']==at(0,16,1800)[0].isoformat()
    assert r['doppler_profile_maximum_interval_end']==at(2,40,1200)[0].isoformat()
    assert r['doppler_profile_minimum_shift_khz']==-2.43
    assert r['doppler_profile_minimum_range_rate_km_s']==5.0
    assert r['doppler_profile_minimum_interval_start']==at(6,44,1100)[0].isoformat()
    assert r['doppler_profile_total_swing_khz']==4.86
    assert r['doppler_profile_mean_abs_shift_khz']==1.72
    assert r['doppler_profile_highest_received_mhz']==145.80243
    assert r['doppler_profile_lowest_received_mhz']==145.79757
    assert r['doppler_profile_sign_change_count']==1
    assert r['doppler_profile_single_zero_crossing'] is True
    assert r['doppler_profile_crossing_start']==at(4,50,900)[0].isoformat()
    assert r['doppler_profile_crossing_end']==at(4,50,900)[0].isoformat()
    assert r['doppler_profile_closest_sample_time']==at(4,50,900)[0].isoformat()
    assert r['doppler_profile_interval_count']==4
    assert r['doppler_profile_sample_count']==5
    assert 'sampled Doppler profile' in r['doppler_profile_verdict']
    assert 'understate' in r['doppler_profile_note']
    assert 'do not replace the instantaneous' in r['doppler_profile_note']

def test_pass_doppler_profile_scaling_flat_and_irregular():
    import app
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,range_km):
        return (t0+timedelta(minutes=minutes),el,range_km)
    samples=[at(0,16,1800),at(2,40,1200),at(4,50,900),
             at(6,44,1100),at(8,16,1700)]
    # Doubling the downlink frequency doubles every shift:
    # swing about 9.73 kHz at 291.6 MHz against 4.86 kHz
    # at 145.8 MHz, same zero crossing.
    r=app.pass_doppler_profile(samples,291.6)
    assert r['doppler_profile_maximum_shift_khz']==4.86
    assert r['doppler_profile_total_swing_khz']==9.73
    assert r['doppler_profile_single_zero_crossing'] is True
    # Flat minimum: rates -5.0, 0, +5.0 km/s. The zero
    # interval is ignored for sign flips, so still one
    # crossing, bracketed across the flat stretch.
    r=app.pass_doppler_profile(
        [at(0,20,1500),at(2,50,900),at(4,50,900),
         at(6,20,1500)])
    assert r['doppler_profile_maximum_shift_khz']==2.43
    assert r['doppler_profile_minimum_shift_khz']==-2.43
    assert r['doppler_profile_sign_change_count']==1
    assert r['doppler_profile_single_zero_crossing'] is True
    assert r['doppler_profile_crossing_start']==at(2,50,900)[0].isoformat()
    assert r['doppler_profile_crossing_end']==at(4,50,900)[0].isoformat()
    assert 'flat stretch' in r['doppler_profile_verdict']
    # Irregular spacing divides by real elapsed seconds:
    # 1500 to 1200 km in 60 s is -5.0 km/s (+2.43 kHz),
    # 1200 to 1800 km in 180 s is +3.33 km/s (-1.62 kHz).
    r=app.pass_doppler_profile(
        [at(0,20,1500),at(1,50,1200),at(4,20,1800)])
    assert r['doppler_profile_first_interval_shift_khz']==2.43
    assert r['doppler_profile_last_interval_shift_khz']==-1.62
    assert r['doppler_profile_total_swing_khz']==4.05
    # Approaching only: no sign change, no crossing claimed.
    r=app.pass_doppler_profile(
        [at(0,20,1800),at(2,40,1200),at(4,50,900)])
    assert r['doppler_profile_minimum_shift_khz']>0
    assert r['doppler_profile_sign_change_count']==0
    assert r['doppler_profile_single_zero_crossing'] is False
    assert r['doppler_profile_crossing_start'] is None
    assert 'no sampled receding interval' in r['doppler_profile_verdict']

def test_pass_doppler_profile_truncated_and_bad_input():
    import app, math
    from datetime import timedelta
    t0=datetime(2026,1,1,tzinfo=timezone.utc)
    def at(minutes,el,range_km):
        return (t0+timedelta(minutes=minutes),el,range_km)
    samples=[at(0,16,1800),at(2,40,1200),at(4,50,900),
             at(6,44,1100),at(8,16,1700)]
    r=app.pass_doppler_profile(samples,complete=False)
    assert r['doppler_profile_available'] is False
    assert r['doppler_profile_maximum_shift_khz'] is None
    assert r['doppler_profile_total_swing_khz'] is None
    assert 'truncated' in r['doppler_profile_verdict']
    naive=(datetime(2026,1,1),40,1200)
    cases=[None,[],'nope',[at(0,20,1500),at(2,50,900)],
           [at(0,20,1500),at(6,50,900),at(8,20,1500)],
           [at(4,50,900),at(2,40,1200),at(0,16,1800)],
           [at(0,5,1800),at(2,40,1200),at(4,50,900)],
           [at(0,16,0),at(2,40,1200),at(4,50,900)],
           [at(0,16,True),at(2,40,1200),at(4,50,900)],
           [at(0,16,math.nan),at(2,40,1200),at(4,50,900)],
           [at(0,16,1800),naive,at(4,50,900)],
           [(t0,16),at(2,40,1200),at(4,50,900)]]
    for bad in cases:
        r=app.pass_doppler_profile(bad)
        assert r['doppler_profile_available'] is False
        assert r['doppler_profile_maximum_shift_khz'] is None
        assert r['doppler_profile_total_swing_khz'] is None
        assert r['doppler_profile_verdict'].startswith('unavailable, ')
        assert 'understate' in r['doppler_profile_note']
    for bad_frequency in [0,-145.8,10001,'145.8',True,math.nan,None]:
        r=app.pass_doppler_profile(samples,bad_frequency)
        assert r['doppler_profile_available'] is False
        assert r['doppler_profile_downlink_mhz'] is None
        assert r['doppler_profile_verdict'].startswith('unavailable, ')

def test_track_passes_carry_doppler_profile(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['doppler_profile_available'] is True
    assert p['doppler_profile_downlink_mhz']==145.8
    # Approaching intervals shift up, receding intervals
    # shift down, and the swing spans the two extremes.
    assert p['doppler_profile_maximum_shift_khz']>0
    assert p['doppler_profile_minimum_shift_khz']<0
    assert abs(p['doppler_profile_total_swing_khz']
               -(p['doppler_profile_maximum_shift_khz']
                 -p['doppler_profile_minimum_shift_khz']))<=0.02
    assert p['doppler_profile_highest_received_mhz']>145.8
    assert p['doppler_profile_lowest_received_mhz']<145.8
    assert p['doppler_profile_single_zero_crossing'] is True
    assert p['doppler_profile_crossing_start']==p['doppler_profile_closest_sample_time']
    assert 'sampled Doppler profile' in p['doppler_profile_verdict']
    assert 'do not replace the instantaneous' in p['doppler_profile_note']
    # The instantaneous Doppler estimates still sit beside it.
    assert 'doppler_shift_khz' in p['doppler_peak']
    # Overhead for the whole synthetic window: truncated at
    # both edges, so no Doppler profile is claimed.
    monkeypatch.setattr(app,'position',lambda sat,dt:{'lat':38.8943,'lon':-77.4311,'alt_km':420,'speed_kmh':27600})
    p=app.track('ISS (ZARYA)',38.8943,-77.4311)['passes'][0]
    assert p['doppler_profile_available'] is False
    assert p['doppler_profile_total_swing_khz'] is None
    assert 'truncated' in p['doppler_profile_verdict']

def test_solar_phase_hand_checked_angles():
    import app, math
    # Sun toward +x, satellite at (7000, 0, 0), observer placed
    # 1000 km from it at the stated phase angle, so the angle at
    # the satellite is exact by construction.
    def at_phase(deg):
        observer=(7000+1000*math.cos(math.radians(deg)),
                  1000*math.sin(math.radians(deg)),0)
        return app._solar_phase_from_vectors(
            (1,0,0),(7000,0,0),observer)
    # Full: lit share 100 percent, Lambert factor 1, no penalty.
    r=at_phase(0)
    assert r['solar_phase_angle_deg']==0.0
    assert r['solar_phase_illuminated_fraction_pct']==100.0
    assert r['solar_phase_lambert_factor']==1.0
    assert r['solar_phase_magnitude_penalty_vs_full']==0.0
    # 60 degrees: (1+cos60)/2 is 75 percent lit, Lambert factor
    # ((pi-pi/3)*0.5+sin60)/pi is about 0.609, penalty about
    # 0.538 magnitudes. Brightness falls faster than lit share.
    r=at_phase(60)
    assert r['solar_phase_angle_deg']==60.0
    assert r['solar_phase_illuminated_fraction_pct']==75.0
    assert r['solar_phase_lambert_factor']==0.609
    assert r['solar_phase_magnitude_penalty_vs_full']==0.538
    # Half phase: 50 percent lit but factor 1/pi, about 0.318,
    # penalty about 1.243 magnitudes.
    r=at_phase(90)
    assert r['solar_phase_illuminated_fraction_pct']==50.0
    assert r['solar_phase_lambert_factor']==0.3183
    assert r['solar_phase_magnitude_penalty_vs_full']==1.243
    # 120 degrees: 25 percent lit, factor about 0.109.
    r=at_phase(120)
    assert r['solar_phase_illuminated_fraction_pct']==25.0
    assert r['solar_phase_lambert_factor']==0.109
    assert r['solar_phase_magnitude_penalty_vs_full']==2.406
    # Backlit: nothing lit, factor zero, and no finite penalty
    # is invented from floating point dust.
    r=at_phase(180)
    assert r['solar_phase_angle_deg']==180.0
    assert r['solar_phase_illuminated_fraction_pct']==0.0
    assert r['solar_phase_lambert_factor']==0.0
    assert r['solar_phase_magnitude_penalty_vs_full'] is None

def test_solar_phase_overhead_chantilly_and_shadow_honesty():
    import app
    pos={'lat':38.8943,'lon':-77.4311,'alt_km':420}
    obs=(38.8943,-77.4311)
    # 6 PM Eastern Dec 23 2026 (23:00 UTC), the classic dusk
    # pass window: sunlit, phase about 77.2 degrees, about
    # 61.1 percent of the visible disk lit.
    r=app.solar_phase_estimate(
        pos,datetime(2026,12,23,23,tzinfo=timezone.utc),*obs)
    assert r['solar_phase_eclipse_status']=='sunlit'
    assert r['solar_phase_angle_deg']==77.2
    assert r['solar_phase_illuminated_fraction_pct']==61.1
    assert r['solar_phase_lambert_factor']==0.4369
    assert r['solar_phase_magnitude_penalty_vs_full']==0.899
    assert 'more than half' in r['solar_phase_verdict']
    assert 'not an apparent magnitude' in r['solar_phase_note']
    # Noon Eastern the same day: still sunlit overhead, but the
    # phase is about 117.6 degrees, only about 26.8 percent lit,
    # so geometry dims it before the bright sky is even counted.
    r=app.solar_phase_estimate(
        pos,datetime(2026,12,23,17,tzinfo=timezone.utc),*obs)
    assert r['solar_phase_angle_deg']==117.6
    assert r['solar_phase_illuminated_fraction_pct']==26.8
    assert 'less than half' in r['solar_phase_verdict']
    # Midnight Eastern: geometric phase is near full, about
    # 15.6 degrees and 98.2 percent, but the satellite is in
    # Earth shadow, so the verdict must not call it lit.
    r=app.solar_phase_estimate(
        pos,datetime(2026,12,24,5,tzinfo=timezone.utc),*obs)
    assert r['solar_phase_eclipse_status']=='in earth shadow'
    assert r['solar_phase_angle_deg']==15.6
    assert r['solar_phase_illuminated_fraction_pct']==98.2
    assert 'lights nothing' in r['solar_phase_verdict']

def test_solar_phase_bad_input():
    import app, math, pytest
    pos={'lat':38.8943,'lon':-77.4311,'alt_km':420}
    dt=datetime(2026,12,23,23,tzinfo=timezone.utc)
    bad_positions=[None,{}, {'lat':91,'lon':0,'alt_km':420},
                   {'lat':0,'lon':181,'alt_km':420},
                   {'lat':0,'lon':0,'alt_km':-1},
                   {'lat':True,'lon':0,'alt_km':420},
                   {'lat':math.nan,'lon':0,'alt_km':420}]
    for bad in bad_positions:
        with pytest.raises(ValueError):
            app.solar_phase_estimate(bad,dt,38.8943,-77.4311)
    for bad_obs in [(91,0),(0,181),(True,0),(math.inf,0)]:
        with pytest.raises(ValueError):
            app.solar_phase_estimate(pos,dt,*bad_obs)
    # Degenerate vectors raise instead of dividing by zero.
    with pytest.raises(ValueError):
        app._solar_phase_from_vectors((0,0,0),(7000,0,0),(6371,0,0))
    with pytest.raises(ValueError):
        app._solar_phase_from_vectors((1,0,0),(7000,0,0),(7000,0,0))
    with pytest.raises(ValueError):
        app._solar_phase_from_vectors((1,0),(7000,0,0),(6371,0,0))

def test_track_carries_solar_phase_current_and_peak(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    current=result['current']
    assert 0<=current['solar_phase_angle_deg']<=180
    assert 0<=current['solar_phase_illuminated_fraction_pct']<=100
    assert 0<=current['solar_phase_lambert_factor']<=1
    assert 'not an apparent magnitude' in current['solar_phase_note']
    peak=result['passes'][0]['peak_solar_phase']
    assert 0<=peak['solar_phase_angle_deg']<=180
    assert peak['solar_phase_eclipse_status'] in (
        'sunlit','in earth shadow','near shadow edge')
    assert peak['solar_phase_verdict']
    # Phase sits beside, and does not replace, the visibility
    # and eclipse verdicts.
    assert 'visibility_verdict' in result['passes'][0]['peak_visibility']
    assert 'eclipse_status' in result['passes'][0]['peak_eclipse']

def test_refraction_hand_checked_elevations():
    import app
    # Saemundsson from true altitude: R arcmin equals 1.02
    # over tan(h plus 10.3 over (h plus 5.11)). At h 0 the
    # angle inside is about 2.016 degrees, tan about
    # 0.03519, R about 28.98 arcminutes, apparent about
    # 0.483 degrees, about 0.935 of a 31 arcminute Moon.
    r=app.atmospheric_refraction_estimate(0)
    assert r['refraction_available'] is True
    assert r['refraction_arcmin']==28.98
    assert r['refraction_deg']==0.483
    assert r['refraction_apparent_elevation_deg']==0.483
    assert r['refraction_moon_diameters']==0.935
    assert 'noticeable lift' in r['refraction_verdict']
    # At the 10 degree pass threshold: inside angle about
    # 10.682 degrees, R about 5.41 arcminutes, apparent
    # about 10.090 degrees.
    r=app.atmospheric_refraction_estimate(10)
    assert r['refraction_arcmin']==5.41
    assert r['refraction_apparent_elevation_deg']==10.0901
    assert r['refraction_moon_diameters']==0.174
    # At 45 degrees R is about 1.01 arcminutes, and
    # overhead the lift is zero, never negative dust.
    r=app.atmospheric_refraction_estimate(45)
    assert r['refraction_arcmin']==1.01
    assert r['refraction_apparent_elevation_deg']==45.0169
    assert 'small lift' in r['refraction_verdict']
    r=app.atmospheric_refraction_estimate(90)
    assert r['refraction_arcmin']==0.0
    assert r['refraction_apparent_elevation_deg']==90.0
    assert 'negligible lift' in r['refraction_verdict']
    assert 'standard conditions' in r['refraction_note']
    assert 'stay geometric' in r['refraction_note']

def test_refraction_falls_with_elevation_and_below_horizon():
    import app
    lifts=[app.atmospheric_refraction_estimate(h)['refraction_arcmin']
           for h in (0,5,10,16,30,45,60,90)]
    # Hand values: about 28.98, 9.67, 5.41, 3.45, 1.75,
    # 1.01, 0.59 and 0 arcminutes, strictly falling.
    assert lifts==[28.98,9.67,5.41,3.45,1.75,1.01,0.59,0.0]
    assert all(a>b for a,b in zip(lifts,lifts[1:]))
    # Apparent elevation always sits above geometric.
    for h in (0,10,30,60):
        r=app.atmospheric_refraction_estimate(h)
        assert r['refraction_apparent_elevation_deg']>h
    # Below the geometric horizon nothing is claimed,
    # rather than extrapolating the fit.
    r=app.atmospheric_refraction_estimate(-20)
    assert r['refraction_available'] is False
    assert r['refraction_arcmin'] is None
    assert r['refraction_apparent_elevation_deg'] is None
    assert r['refraction_geometric_elevation_deg']==-20.0
    assert 'below the geometric horizon' in r['refraction_verdict']

def test_refraction_bad_input():
    import app, math, pytest
    for bad in (None,'10',True,math.nan,math.inf,90.1,180):
        with pytest.raises(ValueError):
            app.atmospheric_refraction_estimate(bad)

def test_track_carries_refraction_current_and_peak(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    current=result['current']
    # Current may sit below the horizon, so availability
    # must agree with the sign of its elevation either way.
    assert current['refraction_available']==(
        current['elevation_deg']>=0)
    assert 'standard conditions' in current['refraction_note']
    # Peak is above the 10 degree threshold by
    # construction, so its lift is positive but no more
    # than the 5.41 arcminutes at exactly 10 degrees.
    peak=result['passes'][0]['peak_refraction']
    assert peak['refraction_available'] is True
    assert 0<peak['refraction_arcmin']<=5.41
    assert (peak['refraction_apparent_elevation_deg']
            >peak['refraction_geometric_elevation_deg'])
    assert 'Apparent elevation (refraction estimate)' in app.HTML
    assert 'Refraction at peak' in app.HTML

def test_equatorial_look_vector_hand_checked():
    import app
    # Vector (1, 0, 0) at LST 0: RA 0h, Dec 0, on the meridian.
    r=app._equatorial_look_from_vector((1,0,0),0)
    assert r['look_right_ascension_hours']==0.0
    assert r['look_right_ascension_formatted']=='0h 00m 00s'
    assert r['look_declination_deg']==0.0
    assert r['look_hour_angle_hours']==0.0
    # Vector (0, 1, 0): RA 90 degrees is 6h, and at LST 0 the
    # hour angle is minus 6h, east of the meridian.
    r=app._equatorial_look_from_vector((0,1,0),0)
    assert r['look_right_ascension_deg']==90.0
    assert r['look_right_ascension_hours']==6.0
    assert r['look_hour_angle_deg']==-90.0
    assert r['look_hour_angle_hours']==-6.0
    # Vector (1, 0, 1) at LST 45 degrees: Dec plus 45 degrees
    # from asin(1 over sqrt(2)), hour angle plus 3h, west.
    r=app._equatorial_look_from_vector((1,0,1),45)
    assert r['look_declination_deg']==45.0
    assert r['look_declination_formatted']=='+45 deg 00 arcmin 00 arcsec'
    assert r['look_hour_angle_hours']==3.0
    assert r['look_local_sidereal_time_formatted']=='3h 00m 00s'
    # Formatting carries instead of printing 60 seconds, and a
    # small negative declination keeps its sign.
    assert app._format_ra_hours(23.9999)=='0h 00m 00s'
    assert app._format_declination_deg(-0.5)=='-0 deg 30 arcmin 00 arcsec'

def test_equatorial_look_overhead_and_below_horizon():
    import app
    pos={'lat':38.8943,'lon':-77.4311,'alt_km':420}
    # Overhead Chantilly at any time: Dec equals observer
    # latitude, RA equals LST, hour angle zero, by definition
    # of the zenith crossing the meridian.
    for dt in (datetime(2026,12,23,23,tzinfo=timezone.utc),
               datetime(2026,6,1,3,4,5,tzinfo=timezone.utc)):
        r=app.equatorial_look_coordinates(pos,dt,38.8943,-77.4311)
        assert r['look_declination_deg']==38.894
        assert r['look_right_ascension_deg']==r['look_local_sidereal_time_deg']
        assert r['look_hour_angle_deg']==0.0
        assert r['look_above_horizon'] is True
        assert 'meridian' in r['look_coordinates_verdict']
        assert 'not J2000' in r['look_coordinates_note']
    # Equator observer, satellite over lon plus 90 at 420 km:
    # topocentric vector is (minus 6371, 6791, 0) in Earth fixed
    # terms, so Dec 0, hour angle minus atan2(6791, minus 6371)
    # about minus 133.172 degrees, elevation about minus
    # 43.172 degrees, reported but flagged not observable.
    r=app.equatorial_look_coordinates(
        {'lat':0,'lon':90,'alt_km':420},
        datetime(2026,12,23,23,tzinfo=timezone.utc),0,0)
    assert r['look_declination_deg']==0.0
    assert r['look_hour_angle_deg']==-133.172
    assert r['look_elevation_deg']==-43.172
    assert r['look_above_horizon'] is False
    assert 'not observable' in r['look_coordinates_verdict']

def test_equatorial_look_pole_and_bad_input():
    import app, math, pytest
    # At the celestial pole RA and hour angle are undefined,
    # so they are None instead of atan2 dust, Dec still 90.
    r=app._equatorial_look_from_vector((0,0,5),123)
    assert r['look_declination_deg']==90.0
    assert r['look_right_ascension_deg'] is None
    assert r['look_hour_angle_deg'] is None
    pos={'lat':38.8943,'lon':-77.4311,'alt_km':420}
    dt=datetime(2026,12,23,23,tzinfo=timezone.utc)
    # A naive datetime is rejected rather than silently read
    # as local time, which would rotate coordinates by hours.
    with pytest.raises(ValueError):
        app.equatorial_look_coordinates(
            pos,datetime(2026,12,23,23),38.8943,-77.4311)
    for bad in (None,{}, {'lat':91,'lon':0,'alt_km':420},
                {'lat':0,'lon':0,'alt_km':-1},
                {'lat':math.nan,'lon':0,'alt_km':420}):
        with pytest.raises(ValueError):
            app.equatorial_look_coordinates(bad,dt,38.8943,-77.4311)
    for bad_obs in [(91,0),(0,181),(True,0)]:
        with pytest.raises(ValueError):
            app.equatorial_look_coordinates(pos,dt,*bad_obs)
    with pytest.raises(ValueError):
        app._equatorial_look_from_vector((0,0,0),0)
    with pytest.raises(ValueError):
        app._equatorial_look_from_vector((1,0),0)

def test_track_carries_equatorial_current_and_peak(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    current=result['current']
    assert 0<=current['look_right_ascension_deg']<360
    assert -90<=current['look_declination_deg']<=90
    assert -180<=current['look_hour_angle_deg']<180
    assert 'not J2000' in current['look_coordinates_note']
    peak=result['passes'][0]['peak_equatorial']
    assert peak['look_above_horizon'] is True
    assert 0<=peak['look_right_ascension_hours']<24
    assert peak['look_coordinates_verdict']
    assert 'Equatorial look coordinates' in app.HTML
    assert 'Equatorial coordinates at peak' in app.HTML

def test_solar_elongation_vector_hand_checked():
    import app
    # Sun toward +x, observer at the origin, so the look
    # vector is the satellite vector itself. Same direction
    # is 0 degrees, perpendicular is 90, opposite is 180,
    # and (1, 1, 0) sits at 45 degrees by equal components.
    r=app._solar_elongation_from_vectors((1,0,0),(5,0,0),(0,0,0))
    assert r['solar_elongation_deg']==0.0
    assert r['solar_elongation_side']=='aligned with the Sun direction'
    r=app._solar_elongation_from_vectors((1,0,0),(1,1,0),(0,0,0))
    assert r['solar_elongation_deg']==45.0
    assert r['solar_elongation_signed_deg']==45.0
    assert r['solar_elongation_side']=='east of the Sun'
    # Right ascension difference signs the side: +y is 90
    # degrees east of the Sun, minus y is 90 west, while the
    # elongation itself is 90 either way.
    r=app._solar_elongation_from_vectors((1,0,0),(0,1,0),(0,0,0))
    assert r['solar_elongation_deg']==90.0
    assert r['solar_elongation_signed_deg']==90.0
    r=app._solar_elongation_from_vectors((1,0,0),(0,-1,0),(0,0,0))
    assert r['solar_elongation_deg']==90.0
    assert r['solar_elongation_signed_deg']==-90.0
    assert r['solar_elongation_side']=='west of the Sun'
    r=app._solar_elongation_from_vectors((1,0,0),(-5,0,0),(0,0,0))
    assert r['solar_elongation_deg']==180.0
    assert r['solar_elongation_side']=='opposite the Sun'
    # At a celestial pole the separation is still 90 degrees
    # from a Sun on the equator, but east or west is
    # undefined and reported as such, not as atan2 dust.
    r=app._solar_elongation_from_vectors((1,0,0),(0,0,5),(0,0,0))
    assert r['solar_elongation_deg']==90.0
    assert r['solar_elongation_signed_deg'] is None
    assert 'undefined' in r['solar_elongation_side']

def test_solar_elongation_overhead_chantilly():
    import app
    pos={'lat':38.8943,'lon':-77.4311,'alt_km':420}
    # Overhead, elongation is 90 minus Sun elevation by the
    # dot product of the vertical with the Sun direction.
    # Noon Eastern Dec 23 2026: Sun 27.6 up, elongation
    # 62.4. Six PM: Sun 12.8 down, elongation 102.8, east
    # of the Sun on the evening side. Midnight: Sun 74.4
    # down, elongation 164.4, roughly opposite the Sun,
    # where the eclipse check separately says shadow.
    cases=[(datetime(2026,12,23,17,tzinfo=timezone.utc),27.6,62.4),
           (datetime(2026,12,23,23,tzinfo=timezone.utc),-12.8,102.8),
           (datetime(2026,12,24,5,tzinfo=timezone.utc),-74.4,164.4)]
    for dt,sun_el,elongation in cases:
        r=app.solar_elongation_estimate(pos,dt,38.8943,-77.4311)
        assert r['solar_elongation_sun_elevation_deg']==sun_el
        assert r['solar_elongation_deg']==elongation
        assert r['solar_elongation_above_horizon'] is True
        assert 'not a glare' in r['solar_elongation_note']
    r=app.solar_elongation_estimate(
        pos,datetime(2026,12,23,23,tzinfo=timezone.utc),
        38.8943,-77.4311)
    assert r['solar_elongation_side']=='east of the Sun'
    assert 'well separated' in r['solar_elongation_verdict']
    r=app.solar_elongation_estimate(
        pos,datetime(2026,12,24,5,tzinfo=timezone.utc),
        38.8943,-77.4311)
    assert 'roughly opposite' in r['solar_elongation_verdict']
    # Antipode of Chantilly: look direction exactly
    # reversed, so elongation is 180 minus the overhead
    # 102.8, which is 77.2, but below the horizon and
    # flagged not observable instead of dressed up.
    r=app.solar_elongation_estimate(
        {'lat':-38.8943,'lon':102.5689,'alt_km':420},
        datetime(2026,12,23,23,tzinfo=timezone.utc),
        38.8943,-77.4311)
    assert r['solar_elongation_deg']==77.2
    assert r['solar_elongation_above_horizon'] is False
    assert 'not observable' in r['solar_elongation_verdict']

def test_solar_elongation_bad_input():
    import app, math, pytest
    pos={'lat':38.8943,'lon':-77.4311,'alt_km':420}
    dt=datetime(2026,12,23,23,tzinfo=timezone.utc)
    # A naive datetime is rejected rather than silently read
    # as local time, which would swing the Sun direction.
    with pytest.raises(ValueError):
        app.solar_elongation_estimate(
            pos,datetime(2026,12,23,23),38.8943,-77.4311)
    for bad in (None,{}, {'lat':91,'lon':0,'alt_km':420},
                {'lat':0,'lon':181,'alt_km':420},
                {'lat':0,'lon':0,'alt_km':-1},
                {'lat':math.nan,'lon':0,'alt_km':420}):
        with pytest.raises(ValueError):
            app.solar_elongation_estimate(bad,dt,38.8943,-77.4311)
    for bad_obs in [(91,0),(0,181),(True,0)]:
        with pytest.raises(ValueError):
            app.solar_elongation_estimate(pos,dt,*bad_obs)
    with pytest.raises(ValueError):
        app._solar_elongation_from_vectors((0,0,0),(1,0,0),(0,0,0))
    with pytest.raises(ValueError):
        app._solar_elongation_from_vectors((1,0,0),(1,1,1),(1,1,1))
    with pytest.raises(ValueError):
        app._solar_elongation_from_vectors((1,0),(1,0,0),(0,0,0))

def test_track_carries_solar_elongation_current_and_peak(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    current=result['current']
    assert 0<=current['solar_elongation_deg']<=180
    assert current['solar_elongation_side']
    assert 'not a glare' in current['solar_elongation_note']
    peak=result['passes'][0]['peak_solar_elongation']
    assert 0<=peak['solar_elongation_deg']<=180
    assert peak['solar_elongation_above_horizon'] is True
    assert peak['solar_elongation_verdict']
    # Elongation sits beside, and does not replace, phase
    # angle at the satellite or the visibility verdict.
    assert 'solar_phase_angle_deg' in result['passes'][0]['peak_solar_phase']
    assert 'visibility_verdict' in result['passes'][0]['peak_visibility']
    assert 'Solar elongation from you' in app.HTML
    assert 'Solar elongation at peak' in app.HTML

def test_parallax_vector_hand_checked():
    import app, math
    # Observer at (6371, 0, 0). Satellite overhead along the
    # same radial line: geocentric and look directions
    # coincide, parallax zero.
    assert app._parallax_from_vectors(
        (6791,0,0),(6371,0,0))==0.0
    # Satellite on the horizon at 420 km altitude: slant
    # range sqrt(6791 squared minus 6371 squared) is about
    # 2351.178 km along +y, and parallax is the horizon
    # maximum asin(6371 over 6791), about 69.744 degrees.
    assert app._parallax_from_vectors(
        (6371,math.sqrt(6791**2-6371**2),0),(6371,0,0))==69.744
    # Satellite over longitude plus 90 at 420 km: angle
    # between (0, 6791, 0) and look vector (minus 6371,
    # 6791, 0) is atan(6371 over 6791), about 43.172
    # degrees, matching the below horizon geometry the
    # equatorial test reports at elevation minus 43.172.
    assert app._parallax_from_vectors(
        (0,6791,0),(6371,0,0))==43.172

def test_parallax_overhead_elevation_law_and_geo():
    import app, math
    # Directly overhead Chantilly at 420 km: zero parallax,
    # horizon maximum asin(6371 over 6791) about 69.744.
    r=app.topocentric_parallax_estimate(
        {'lat':38.8943,'lon':-77.4311,'alt_km':420},
        38.8943,-77.4311)
    assert r['parallax_deg']==0.0
    assert r['parallax_horizontal_max_deg']==69.744
    assert r['parallax_above_horizon'] is True
    assert 'nearly overhead' in r['parallax_verdict']
    assert 'already include this shift' in r['parallax_note']
    # Law of sines, sin(parallax) equals 6371 cos(elevation)
    # over 6791: at 45 degrees elevation about 41.558
    # degrees, at the 10 degree pass threshold about
    # 67.503. Build those elevations by bisecting the
    # longitude offset on the equator, then check the
    # reported angle against the hand formula.
    for target,expected in ((45,41.558),(10,67.503)):
        lo,hi=0.0,90.0
        for _ in range(60):
            mid=(lo+hi)/2
            el=app.elevation(
                {'lat':0,'lon':mid,'alt_km':420},0,0)
            if el>target: lo=mid
            else: hi=mid
        r=app.topocentric_parallax_estimate(
            {'lat':0,'lon':(lo+hi)/2,'alt_km':420},0,0)
        assert r['parallax_satellite_elevation_deg']==float(target)
        assert r['parallax_deg']==expected
        assert r['parallax_deg']<r['parallax_horizontal_max_deg']
    # Geostationary altitude: horizon maximum asin(6371
    # over 42157) is only about 8.692 degrees. Over
    # longitude plus 90 it sits below this observer horizon
    # at about minus 8.6 degrees elevation with parallax
    # about 8.594, flagged geometric only, not observable.
    r=app.topocentric_parallax_estimate(
        {'lat':0,'lon':90,'alt_km':35786},0,0)
    assert r['parallax_horizontal_max_deg']==8.692
    assert r['parallax_deg']==8.594
    assert r['parallax_above_horizon'] is False
    assert 'not observable' in r['parallax_verdict']
    # Antipode: directions coincide again at zero, but
    # below the horizon, so zero must not read as overhead.
    r=app.topocentric_parallax_estimate(
        {'lat':-38.8943,'lon':102.5689,'alt_km':420},
        38.8943,-77.4311)
    assert r['parallax_deg']==0.0
    assert r['parallax_above_horizon'] is False
    assert 'not observable' in r['parallax_verdict']

def test_parallax_bad_input():
    import app, math, pytest
    for bad in (None,{}, {'lat':91,'lon':0,'alt_km':420},
                {'lat':0,'lon':181,'alt_km':420},
                {'lat':0,'lon':0,'alt_km':-1},
                {'lat':math.nan,'lon':0,'alt_km':420}):
        with pytest.raises(ValueError):
            app.topocentric_parallax_estimate(bad,38.8943,-77.4311)
    for bad_obs in [(91,0),(0,181),(True,0),(math.inf,0)]:
        with pytest.raises(ValueError):
            app.topocentric_parallax_estimate(
                {'lat':0,'lon':0,'alt_km':420},*bad_obs)
    with pytest.raises(ValueError):
        app._parallax_from_vectors((0,0,0),(6371,0,0))
    with pytest.raises(ValueError):
        app._parallax_from_vectors((6791,0,0),(6791,0,0))
    with pytest.raises(ValueError):
        app._parallax_from_vectors((1,0),(6371,0,0))

def test_track_carries_parallax_current_and_peak(monkeypatch):
    import app
    monkeypatch.setattr(app,'fetch_tle',lambda norad:(*app.SAMPLE_TLE,'test source'))
    calls={'n':0}
    def fake_position(sat,dt):
        calls['n']+=1
        return {'lat':38.8943,'lon':-110+calls['n']*0.4,'alt_km':420,'speed_kmh':27600}
    monkeypatch.setattr(app,'position',fake_position)
    result=app.track('ISS (ZARYA)',38.8943,-77.4311)
    current=result['current']
    assert 0<=current['parallax_deg']<=current['parallax_horizontal_max_deg']
    assert current['parallax_horizontal_max_deg']==69.744
    assert 'already include this shift' in current['parallax_note']
    peak=result['passes'][0]['peak_parallax']
    assert peak['parallax_above_horizon'] is True
    assert 0<=peak['parallax_deg']<=69.744
    assert peak['parallax_verdict']
    # Parallax sits beside, and does not replace, the
    # equatorial coordinates that already include it.
    assert 'look_right_ascension_deg' in result['passes'][0]['peak_equatorial']
    assert 'Topocentric parallax angle' in app.HTML
    assert 'Parallax at peak' in app.HTML
