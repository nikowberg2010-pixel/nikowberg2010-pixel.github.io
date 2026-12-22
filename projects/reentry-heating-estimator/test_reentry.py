"""Tests for the Reentry Heating Estimator. Run: python test_reentry.py"""
import math
import app


def test_sutton_graves_formula():
    # Hand computed: k=1.7415e-8, rho=0.001, Rn=2.65, V=11000
    expected = 1.7415e-8 * math.sqrt(0.001 / 2.65) * 11000 ** 3
    got = app.sutton_graves(0.001, 2.65, 11000, 1.7415e-8)
    assert abs(got - expected) < 1e-9
    assert 400 < got < 500  # about 450 W/cm2, lunar return scale


def test_heating_scales_with_velocity_cubed():
    slow = app.sutton_graves(0.001, 2.0, 5000, 1.7415e-8)
    fast = app.sutton_graves(0.001, 2.0, 10000, 1.7415e-8)
    assert abs(fast / slow - 8.0) < 1e-9


def test_bigger_nose_radius_reduces_heating():
    sharp = app.sutton_graves(0.001, 0.5, 11000, 1.7415e-8)
    blunt = app.sutton_graves(0.001, 4.0, 11000, 1.7415e-8)
    assert blunt < sharp


def test_orion_preset_is_plausible():
    r = app.simulate(**{k: v for k, v in app.PRESETS["orion"].items() if k != "label"})
    assert 100 < r["peak_heating_w_cm2"] < 2000, r["peak_heating_w_cm2"]
    assert 1000 < r["total_heat_load_j_cm2"] < 200000
    assert 1 < r["peak_g"] < 20
    assert 30 < r["altitude_at_peak_heating_km"] < 110
    assert r["series"], "chart data must not be empty"


def test_lunar_return_heats_more_than_leo():
    orion = app.simulate(**{k: v for k, v in app.PRESETS["orion"].items() if k != "label"})
    leo = app.simulate(**{k: v for k, v in app.PRESETS["leo"].items() if k != "label"})
    assert orion["peak_heating_w_cm2"] > leo["peak_heating_w_cm2"]


def test_steeper_entry_raises_peak_heating_and_g():
    shallow = app.simulate(angle_deg=-4.0)
    steep = app.simulate(angle_deg=-12.0)
    assert steep["peak_heating_w_cm2"] > shallow["peak_heating_w_cm2"]
    assert steep["peak_g"] > shallow["peak_g"]


def test_mars_preset_runs():
    r = app.simulate(**{k: v for k, v in app.PRESETS["mars"].items() if k != "label"})
    assert r["planet"] == "Mars"
    assert r["peak_heating_w_cm2"] > 0


def test_materials_verdicts_present():
    r = app.simulate()
    assert len(r["materials"]) == 4
    for m in r["materials"]:
        assert m["verdict"] in ("Within approximate limits", "Exceeds approximate limits")


def test_api_endpoint():
    client = app.app.test_client()
    resp = client.get("/api/simulate?velocity_ms=11000&angle_deg=-6.5")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["peak_heating_w_cm2"] > 0
    bad = client.get("/api/simulate?angle_deg=5")
    assert bad.status_code == 400


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for test in tests:
        test()
        print("PASS", test.__name__)
    print(f"{len(tests)} tests passed")
