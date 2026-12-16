from datetime import datetime, timezone
from sgp4.api import Satrec
from app import SAMPLE_TLE, elevation, position
def test_sample_position_is_in_low_earth_orbit():
    sat=Satrec.twoline2rv(*SAMPLE_TLE)
    pos=position(sat,datetime(2024,1,1,12,tzinfo=timezone.utc))
    assert 300 < pos['alt_km'] < 500
    assert -90 <= elevation(pos,38.8943,-77.4311) <= 90
