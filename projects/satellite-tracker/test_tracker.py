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
