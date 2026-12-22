import math
import pytest
import app as planner


def test_gps_period_about_twelve_hours():
    # GPS orbits at 20200 km with a period of about 11 hours 58 minutes.
    assert planner.period_min(20200) == pytest.approx(718, abs=3)


def test_iss_altitude_footprint_radius():
    # At 420 km and 10 degree minimum elevation the usable footprint radius
    # is roughly 1400 km.
    lam, radius = planner.footprint(420, 10)
    assert 1200 < radius < 1600
    assert math.degrees(lam) == pytest.approx(12.6, abs=0.6)


def test_higher_altitude_bigger_footprint():
    low = planner.footprint(550, 10)[1]
    high = planner.footprint(20200, 10)[1]
    assert high > 4 * low


def test_higher_min_elevation_shrinks_footprint():
    assert planner.footprint(550, 25)[1] < planner.footprint(550, 10)[1]


def test_cap_fraction_bounds():
    assert planner.cap_fraction(0) == 0
    assert planner.cap_fraction(math.pi) == pytest.approx(1.0)


def test_gps_preset_numbers():
    r = planner.coverage(20200, 55, 24, 6, 10, 38.9)
    assert r["period_min"] == pytest.approx(718, abs=3)
    assert r["footprint_radius_km"] > 7000
    assert r["continuous_coverage_estimate"] is True
    assert r["instant_coverage_upper_pct"] == 100.0
    assert r["overlap_warning"] is True


def test_single_leo_satellite_small_coverage():
    r = planner.coverage(550, 53, 1, 1, 10, 38.9)
    assert r["instant_coverage_upper_pct"] < 5
    assert r["continuous_coverage_estimate"] is False


def test_coverage_grows_with_satellite_count():
    few = planner.coverage(780, 86.4, 6, 6, 10, 38.9)
    many = planner.coverage(780, 86.4, 66, 6, 10, 38.9)
    assert many["instant_coverage_adjusted_pct"] > few["instant_coverage_adjusted_pct"]
    assert many["site_coverage_pct_estimate"] > few["site_coverage_pct_estimate"]


def test_polar_site_unreachable_at_low_inclination():
    r = planner.coverage(550, 30, 100, 10, 10, 89)
    assert r["site_reachable"] is False
    assert r["continuous_coverage_estimate"] is False
    assert r["revisit_gap_min_estimate"] is None


def test_trade_table_monotonic():
    r = planner.coverage(1200, 87, 28, 7, 5, 38.9)
    vals = [t["adjusted_pct"] for t in r["trade_table"]]
    assert vals == sorted(vals)
    assert all(t["upper_pct"] >= t["adjusted_pct"] for t in r["trade_table"])


def test_validation():
    with pytest.raises(ValueError):
        planner.coverage(50, 55, 24, 6, 10, 38.9)
    with pytest.raises(ValueError):
        planner.coverage(550, 53, 10, 20, 10, 38.9)
    with pytest.raises(ValueError):
        planner.coverage(550, 120, 10, 5, 10, 38.9)


def test_api_and_presets():
    client = planner.app.test_client()
    r = client.get("/api/coverage?alt_km=20200&incl_deg=55&sats=24&planes=6&min_el_deg=10&site_lat_deg=38.9")
    assert r.status_code == 200
    assert r.get_json()["continuous_coverage_estimate"] is True
    p = client.get("/api/presets").get_json()
    assert p["GPS like"]["sats"] == 24
    assert p["Iridium like"]["incl_deg"] == 86.4
    bad = client.get("/api/coverage?alt_km=10")
    assert bad.status_code == 400
