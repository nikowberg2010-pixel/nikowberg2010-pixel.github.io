"""Tests for the Orbital Rendezvous Planner physics."""
import math

import pytest

from app import circular_speed, hohmann, orbital_period, plan, R_EARTH


def test_iss_circular_speed():
    # ISS at about 420 km altitude moves at about 7.66 km/s.
    assert circular_speed(R_EARTH + 420) == pytest.approx(7.66, abs=0.02)


def test_iss_period():
    # ISS period is about 92.9 minutes.
    assert orbital_period(R_EARTH + 420) / 60 == pytest.approx(92.9, abs=0.5)


def test_lower_orbit_is_faster_and_shorter_period():
    # The whole point of phasing: lower means faster and a shorter lap.
    assert circular_speed(R_EARTH + 380) > circular_speed(R_EARTH + 420)
    assert orbital_period(R_EARTH + 380) < orbital_period(R_EARTH + 420)


def test_hohmann_leo_raise():
    # Raising 400 km to 800 km takes roughly 220 m/s total.
    burn1, burn2, transfer_time = hohmann(R_EARTH + 400, R_EARTH + 800)
    assert burn1 > 0 and burn2 > 0
    assert (burn1 + burn2) * 1000 == pytest.approx(220, abs=25)
    # Transfer is half an ellipse, a bit under one orbital period.
    assert 40 < transfer_time / 60 < 60


def test_hohmann_lowering_is_retrograde():
    burn1, burn2, _ = hohmann(R_EARTH + 800, R_EARTH + 400)
    assert burn1 < 0 and burn2 < 0


def test_iss_preset_catches_up_from_below():
    result = plan(420, 120, -40)
    assert result["feasible"]
    assert result["catch_up_deg_per_orbit"] > 0
    assert result["burn1_m_s"] > 0 and result["burn2_m_s"] > 0
    assert result["orbits_to_rendezvous"] > 0
    assert result["total_delta_v_m_s"] == pytest.approx(
        result["burn1_m_s"] + result["burn2_m_s"], abs=0.2)


def test_higher_chaser_falls_behind():
    # Speeding up raises the orbit, so a chaser above the target loses angle.
    result = plan(420, 120, 40)
    assert result["catch_up_deg_per_orbit"] < 0


def test_same_orbit_never_catches_up():
    result = plan(420, 120, 0)
    assert not result["feasible"]
    assert result["orbits_to_rendezvous"] is None
    assert result["catch_up_deg_per_orbit"] == 0


def test_bigger_offset_catches_up_faster():
    small = plan(420, 120, -20)
    big = plan(420, 120, -80)
    assert big["catch_up_deg_per_orbit"] > small["catch_up_deg_per_orbit"]
    assert big["total_delta_v_m_s"] > small["total_delta_v_m_s"]


def test_geo_preset():
    result = plan(35786, 25, -120)
    assert result["feasible"]
    assert result["target_period_min"] == pytest.approx(1436, abs=5)
    assert result["catch_up_deg_per_orbit"] > 0


def test_required_lead_angle_is_sane():
    # Target must lead by less than 180 degrees because it moves during transfer.
    result = plan(420, 120, -40)
    assert 0 < result["required_lead_deg"] < 180


def test_rejects_too_low_chaser():
    with pytest.raises(ValueError):
        plan(300, 90, -200)


def test_phase_gap_wraps():
    assert plan(420, 480, -40)["phase_gap_deg"] == 120
