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


def test_climb_gradient_and_obstacle_clearance():
    import math
    r = analyse()
    # Default twin motor setup climbs very steeply over the ground.
    assert r["climb_gradient_pct"] > 25
    assert "very steep" in r["climb_gradient_verdict"]
    # Gradient is climb rate over ground speed, and angle follows it.
    expected = 100 * r["climb_ms"] / r["climb_ground_speed_ms"]
    assert r["climb_gradient_pct"] == pytest.approx(expected, abs=0.2)
    assert r["climb_angle_deg"] == pytest.approx(
        math.degrees(math.atan(expected / 100)), abs=0.2)
    # Clearing 15 m takes the takeoff roll plus the climb distance.
    assert r["distance_to_clear_15m_m"] > r["takeoff_roll_m"]
    assert r["distance_to_clear_15m_m"] == pytest.approx(
        r["takeoff_roll_m"] + 1500 / r["climb_gradient_pct"], abs=0.5)
    # Heavier payload climbs shallower and needs more room to clear.
    heavy = analyse(bottles=6)
    assert heavy["climb_gradient_pct"] < r["climb_gradient_pct"]
    assert heavy["distance_to_clear_15m_m"] > r["distance_to_clear_15m_m"]
    # One motor out also shallows the gradient.
    assert analyse(right_running=False)["climb_gradient_pct"] < r["climb_gradient_pct"]
    # Headwind steepens the ground gradient, tailwind shallows it,
    # even though climb rate itself does not change with wind.
    head = analyse(wind_ms=4, wind_dir_deg=0)
    tail = analyse(wind_ms=4, wind_dir_deg=180)
    assert head["climb_ms"] == tail["climb_ms"]
    assert head["climb_gradient_pct"] > tail["climb_gradient_pct"]
    # No motors means no climb and no fake gradient.
    dead = analyse(left_running=False, right_running=False)
    assert dead["climb_gradient_pct"] is None
    assert dead["distance_to_clear_15m_m"] is None
    assert "cannot climb" in dead["climb_gradient_verdict"]
    # A headwind near climb airspeed makes ground gradient meaningless.
    hover = analyse(wind_ms=12, wind_dir_deg=0)
    assert hover["climb_gradient_pct"] is None
    assert "not meaningful" in hover["climb_gradient_verdict"]
