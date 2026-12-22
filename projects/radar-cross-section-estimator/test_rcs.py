import math
import app


def test_sphere_optical_region():
    assert abs(app.rcs("sphere", 1.0, 10.0, 0) - math.pi) < 1e-9
    assert app.rcs("sphere", 1.0, 10.0, 0) == app.rcs("sphere", 1.0, 10.0, 60)


def test_plate_normal_incidence():
    lam = app.wavelength(10.0)
    expected = 4 * math.pi * 1.0 ** 2 / lam ** 2  # 1 m square plate
    assert abs(app.rcs("plate", 1.0, 10.0, 0) - expected) < 1e-6
    assert expected > 1000  # a 1 m plate at X band is a huge mirror


def test_plate_falls_off_with_angle():
    assert app.rcs("plate", 1.0, 10.0, 30) < app.rcs("plate", 1.0, 10.0, 0) / 100


def test_corner_reflector_peak():
    lam = app.wavelength(10.0)
    expected = 4 * math.pi / (3 * lam ** 2)
    assert abs(app.rcs("corner", 1.0, 10.0, 0) - expected) < 1e-6


def test_cylinder_broadside():
    lam = app.wavelength(10.0)
    expected = 2 * math.pi * (6.0 / 6.0) * 36.0 / lam
    assert abs(app.rcs("cylinder", 6.0, 10.0, 0) - expected) < 1e-6


def test_cone_nose_smaller_than_broadside():
    assert app.rcs("cone", 1.0, 10.0, 0) < app.rcs("cone", 1.0, 10.0, 90)


def test_dbsm_and_fourth_root_law():
    assert abs(app.dbsm(1.0)) < 1e-9
    assert abs(app.dbsm(0.001) + 30) < 1e-9
    assert abs(app.detection_factor(16.0) - 2.0) < 1e-9
    assert abs(app.detection_factor(0.0001) - 0.1) < 1e-9


def test_api_sweep():
    client = app.app.test_client()
    data = client.get("/api/rcs?shape=plate&size=1&freq_ghz=10").get_json()
    assert len(data["points"]) == 46
    assert data["peak"]["angle"] == 0
    assert data["comparisons"]
    assert client.get("/api/rcs?shape=unknown").status_code == 400
