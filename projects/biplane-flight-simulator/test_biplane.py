import pytest
from physics import analyse


def test_default_flies():
    r = analyse()
    assert r["mass_kg"] == 3.05
    assert r["thrust_to_weight"] > 0.5
    assert 25 < r["stall_kmh"] < 45
    assert r["takeoff_roll_m"] is not None and r["takeoff_roll_m"] < 60
    assert r["climb_ms"] > 0
    assert r["stability"] == "stable"


def test_more_payload_raises_stall_and_roll():
    light = analyse(bottles=0)
    heavy = analyse(bottles=6)
    assert heavy["stall_kmh"] > light["stall_kmh"]
    assert heavy["wing_loading_n_m2"] > light["wing_loading_n_m2"]
    assert heavy["takeoff_roll_m"] > light["takeoff_roll_m"]


def test_motor_out_warns_and_cuts_thrust():
    both = analyse()
    one = analyse(right_running=False)
    assert one["thrust_n"] == pytest.approx(both["thrust_n"] / 2, abs=0.2)
    assert any("Motor out" in w for w in one["warnings"])


def test_aft_electronics_destabilises():
    r = analyse(electronics_kg=0.8, electronics_pos_cm=14)
    assert "aft" in r["stability"]
    assert any("CG" in w for w in r["warnings"])


def test_headwind_shortens_roll_tailwind_lengthens():
    head = analyse(wind_ms=4, wind_dir_deg=0)
    tail = analyse(wind_ms=4, wind_dir_deg=180)
    assert head["takeoff_roll_m"] < tail["takeoff_roll_m"]
    assert any("Tailwind" in w for w in tail["warnings"])


def test_no_thrust_no_takeoff():
    r = analyse(left_running=False, right_running=False)
    assert r["takeoff_roll_m"] is None
    assert any("Both motors off" in w for w in r["warnings"])


def test_trim_helps_liftoff_a_little():
    assert analyse(elevator_trim_deg=6)["liftoff_kmh"] < analyse(elevator_trim_deg=-6)["liftoff_kmh"]


def test_bad_input_rejected():
    with pytest.raises(ValueError):
        analyse(bottle_kg=-1)
    with pytest.raises(ValueError):
        analyse(wind_ms=float("nan"))
