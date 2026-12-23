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
    p=result['passes'][0]
    # Synthetic sweep runs west to east, so it approaches then recedes
    # and the Doppler sign flips across the pass.
    assert p['doppler_start']['doppler_shift_khz']>0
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
