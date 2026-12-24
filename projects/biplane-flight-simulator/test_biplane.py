import pytest
from physics import analyse, banked_turn, best_glide, landing_estimate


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


def test_best_glide_engine_out():
    r = analyse()
    # Default draggy biplane: best glide above stall, modest ratio.
    assert r["best_glide_kmh"] == pytest.approx(38.3, abs=0.2)
    assert r["best_glide_kmh"] > r["stall_kmh"]
    assert r["max_glide_ratio"] == pytest.approx(7.14, abs=0.05)
    assert r["glide_sink_ms"] == pytest.approx(1.47, abs=0.05)
    # Still-air range from 100 m is altitude times glide ratio, and
    # time aloft is altitude over sink rate.
    assert r["glide_range_still_air_m"] == pytest.approx(
        100 * r["max_glide_ratio"], abs=1.0)
    assert r["glide_time_s"] == pytest.approx(
        100 / r["glide_sink_ms"], abs=1.0)
    assert "modest glide ratio" in r["glide_verdict"]
    # Default 2 m/s headwind shortens ground range, tailwind extends it.
    assert r["glide_range_ground_m"] < r["glide_range_still_air_m"]
    tail = analyse(wind_ms=4, wind_dir_deg=180)
    assert tail["glide_range_ground_m"] > tail["glide_range_still_air_m"]
    # Weight does not change ratio or still-air range, only speed,
    # sink rate and time aloft.
    heavy = analyse(bottles=6)
    assert heavy["max_glide_ratio"] == r["max_glide_ratio"]
    assert heavy["glide_range_still_air_m"] == r["glide_range_still_air_m"]
    assert heavy["best_glide_kmh"] > r["best_glide_kmh"]
    assert heavy["glide_sink_ms"] > r["glide_sink_ms"]
    assert heavy["glide_time_s"] < r["glide_time_s"]
    # Range and time scale with start altitude.
    low = analyse(glide_altitude_m=50)
    assert low["glide_range_still_air_m"] == pytest.approx(
        r["glide_range_still_air_m"] / 2, abs=0.2)
    assert low["glide_time_s"] == pytest.approx(r["glide_time_s"] / 2, abs=0.2)
    # A headwind stronger than glide horizontal speed drifts backwards.
    strong = analyse(wind_ms=12, wind_dir_deg=0)
    assert strong["glide_range_ground_m"] < 0
    assert any("drifts backwards" in w for w in strong["warnings"])


def test_best_glide_edge_cases():
    # Zero altitude means zero range and time, but a real glide speed.
    ground = best_glide(3.05, altitude_m=0)
    assert ground["glide_range_still_air_m"] == 0
    assert ground["glide_time_s"] == 0
    assert ground["best_glide_kmh"] > 0
    assert "no altitude" in ground["glide_verdict"]
    with pytest.raises(ValueError):
        best_glide(0)
    with pytest.raises(ValueError):
        best_glide(-1)
    with pytest.raises(ValueError):
        best_glide(3.05, altitude_m=-10)
    with pytest.raises(ValueError):
        best_glide(3.05, altitude_m=float("nan"))
    with pytest.raises(ValueError):
        analyse(glide_altitude_m=-5)


def test_banked_turn_default_and_load_factor():
    import math
    r = analyse()
    # Default 30 degree bank: load factor 1 / cos(30), stall speed up
    # by its square root, turn speed keeps a 1.3 stall margin.
    assert r["bank_angle_deg"] == 30.0
    assert r["load_factor_g"] == pytest.approx(1 / math.cos(math.radians(30)), abs=0.01)
    assert r["turn_stall_kmh"] == pytest.approx(
        r["stall_kmh"] * math.sqrt(r["load_factor_g"]), abs=0.2)
    assert r["turn_stall_kmh"] == pytest.approx(34.0, abs=0.2)
    assert r["turn_speed_kmh"] == pytest.approx(1.3 * r["turn_stall_kmh"], abs=0.2)
    assert r["turn_radius_m"] == pytest.approx(26.6, abs=0.5)
    assert r["turn_time_180_s"] == pytest.approx(180 / r["turn_rate_deg_s"], abs=0.2)
    assert "moderate bank" in r["turn_verdict"]
    # Steeper bank: more g, higher turn stall, tighter radius even
    # though the turn is flown faster to keep the stall margin.
    steep = analyse(bank_angle_deg=60)
    assert steep["load_factor_g"] == pytest.approx(2.0, abs=0.01)
    assert steep["turn_stall_kmh"] > r["turn_stall_kmh"]
    assert steep["turn_radius_m"] < r["turn_radius_m"]
    assert steep["turn_rate_deg_s"] > r["turn_rate_deg_s"]
    assert any("Bank 60 degrees" in w for w in steep["warnings"])
    # Heavier payload raises turn stall and widens the turn.
    heavy = analyse(bottles=6)
    assert heavy["turn_stall_kmh"] > r["turn_stall_kmh"]
    assert heavy["turn_radius_m"] > r["turn_radius_m"]


def test_banked_turn_edge_cases():
    # Wings level: load factor 1, turn stall equals straight stall,
    # and there is no radius or turn time to report.
    level = banked_turn(3.05, bank_angle_deg=0)
    assert level["load_factor_g"] == 1.0
    assert level["turn_radius_m"] is None
    assert level["turn_time_180_s"] is None
    assert level["turn_rate_deg_s"] == 0.0
    assert "wings level" in level["turn_verdict"]
    # 45 degrees is the classic 1.41 g case.
    assert banked_turn(3.05, 45)["load_factor_g"] == pytest.approx(1.41, abs=0.01)
    with pytest.raises(ValueError):
        banked_turn(0)
    with pytest.raises(ValueError):
        banked_turn(3.05, bank_angle_deg=80)
    with pytest.raises(ValueError):
        banked_turn(3.05, bank_angle_deg=float("nan"))
    with pytest.raises(ValueError):
        analyse(bank_angle_deg=-5)
    with pytest.raises(ValueError):
        analyse(bank_angle_deg=90)


def test_landing_estimate_default_and_wind():
    r = analyse()
    # Default: approach 1.3 x stall, touchdown 1.15 x stall, and the
    # 2 m/s headwind cuts touchdown ground speed below airspeed.
    assert r["approach_kmh"] == pytest.approx(1.3 * r["stall_kmh"], abs=0.2)
    assert r["touchdown_kmh"] == pytest.approx(1.15 * r["stall_kmh"], abs=0.2)
    assert r["touchdown_ground_kmh"] == pytest.approx(
        r["touchdown_kmh"] - 7.2, abs=0.2)
    assert r["landing_roll_m"] == pytest.approx(12.7, abs=0.5)
    assert r["landing_total_m"] == pytest.approx(
        r["landing_air_distance_m"] + r["landing_roll_m"], abs=0.2)
    assert r["landing_total_m"] == pytest.approx(100.0, abs=1.0)
    assert "short ground roll" in r["landing_verdict"]
    # A 3 m/s tailwind stretches both segments a lot: touchdown
    # ground speed jumps and the roll nearly triples.
    tail = landing_estimate(3.05, headwind_ms=-3)
    assert tail["touchdown_ground_kmh"] > r["touchdown_ground_kmh"] + 15
    assert tail["landing_roll_m"] > 2 * r["landing_roll_m"]
    assert tail["landing_total_m"] > r["landing_total_m"] + 50
    assert "tailwind landing" in tail["landing_verdict"]
    tail_r = analyse(wind_ms=3, wind_dir_deg=180)
    assert any("Tailwind landing" in w for w in tail_r["warnings"])
    # Heavier payload touches down faster and rolls farther, and
    # stronger braking shortens the roll.
    heavy = landing_estimate(5.05, headwind_ms=2)
    assert heavy["touchdown_kmh"] > r["touchdown_kmh"]
    assert heavy["landing_roll_m"] > r["landing_roll_m"]
    assert landing_estimate(3.05, 2, brake_mu=0.4)["landing_roll_m"] < r["landing_roll_m"]


def test_landing_estimate_edge_cases():
    # No brakes in a strong tailwind: the wind push at a standstill
    # beats friction, so it never stops and reports None, not a
    # giant fake roll distance.
    stuck = landing_estimate(3.05, headwind_ms=-8, brake_mu=0.0)
    assert stuck["landing_roll_m"] is None
    assert stuck["landing_total_m"] is None
    assert "will not stop" in stuck["landing_verdict"]
    with pytest.raises(ValueError):
        landing_estimate(0)
    with pytest.raises(ValueError):
        landing_estimate(3.05, brake_mu=1.5)
    with pytest.raises(ValueError):
        landing_estimate(3.05, headwind_ms=float("nan"))
    with pytest.raises(ValueError):
        analyse(landing_brake_mu=-0.1)
    with pytest.raises(ValueError):
        analyse(landing_brake_mu=2)


def test_ceiling_estimate_default_above_model_cap():
    from physics import ceiling_estimate
    r = analyse()
    # Sea level climb in the ceiling model matches the climb readout
    # in analyse, so the two can never disagree.
    c = ceiling_estimate(r["mass_kg"], r["thrust_n"])
    assert c["sea_level_climb_ms"] == r["climb_ms"] == 5.16
    # The default twin motor setup is still climbing at 3.38 m/s at
    # the 3000 m cap, so no fake precise ceiling is reported.
    assert c["service_ceiling_m"] is None
    assert c["absolute_ceiling_m"] is None
    assert c["climb_at_ceiling_cap_ms"] == 3.38
    assert "above the cap" in c["ceiling_verdict"]
    assert r["service_ceiling_m"] is None
    assert r["ceiling_model_cap_m"] == 3000.0


def test_ceiling_estimate_fades_with_throttle_and_weight():
    # Less throttle means a lower ceiling inside the cap, and the
    # absolute ceiling sits above the service ceiling.
    low = analyse(throttle=0.35)
    assert low["service_ceiling_m"] == 2196
    lower = analyse(throttle=0.30)
    assert lower["service_ceiling_m"] == 987
    assert lower["absolute_ceiling_m"] == 2804
    assert lower["absolute_ceiling_m"] > lower["service_ceiling_m"]
    # Heavy payload pulls the ceiling down into the cap too.
    heavy = analyse(bottles=8)
    assert heavy["service_ceiling_m"] == 2764
    # One motor out still climbs above the cap in this model, but
    # much more weakly at the cap than both motors.
    one = analyse(right_running=False)
    assert one["service_ceiling_m"] is None
    assert one["climb_at_ceiling_cap_ms"] == 0.73
    assert one["climb_at_ceiling_cap_ms"] < analyse()["climb_at_ceiling_cap_ms"]


def test_ceiling_estimate_edge_cases():
    import pytest
    from physics import ceiling_estimate
    # Barely climbing at sea level: service ceiling is the ground,
    # absolute ceiling is low but real.
    weak = ceiling_estimate(3.05, 6.0)
    assert weak["sea_level_climb_ms"] == 0.09
    assert weak["service_ceiling_m"] == 0.0
    assert weak["absolute_ceiling_m"] == 409
    assert "effectively the ground" in weak["ceiling_verdict"]
    # No thrust means no climb and no ceiling, not zero metres.
    dead = ceiling_estimate(3.05, 0.0)
    assert dead["service_ceiling_m"] is None
    assert dead["absolute_ceiling_m"] is None
    assert "cannot climb" in dead["ceiling_verdict"]
    assert analyse(left_running=False, right_running=False)["service_ceiling_m"] is None
    # A smaller cap is honoured instead of extrapolating past it.
    capped = ceiling_estimate(3.05, 8.0, max_altitude_m=500.0)
    assert capped["service_ceiling_m"] is None
    assert capped["ceiling_model_cap_m"] == 500.0
    for args in [(0, 10), (-1, 10), (3.05, -1), (3.05, float("nan"))]:
        with pytest.raises(ValueError):
            ceiling_estimate(*args)
    with pytest.raises(ValueError):
        ceiling_estimate(3.05, 10, max_altitude_m=0)


def test_crosswind_crab_angle():
    import math
    from physics import crosswind_estimate
    r = analyse()
    # Default wind is a pure 2 m/s headwind, so no crab is needed
    # and track ground speed is approach speed minus the headwind.
    assert r["crab_angle_deg"] == 0.0
    assert r["crab_approach_kmh"] == r["approach_kmh"] == 41.1
    assert r["track_ground_speed_kmh"] == 33.9
    assert r["max_crosswind_15deg_ms"] == 3.0
    # A pure 4 m/s crosswind at 41.1 km/h approach (11.4 m/s) needs
    # asin(4 / 11.4), about 20.5 degrees of crab, past the rule of
    # thumb, and the warning says so with the 15 degree limit.
    cross = analyse(wind_ms=4, wind_dir_deg=90)
    assert cross["crab_angle_deg"] == 20.5
    assert cross["crab_angle_deg"] == pytest.approx(
        math.degrees(math.asin(4 / (41.1 / 3.6))), abs=0.2)
    assert cross["track_ground_speed_kmh"] == 38.5
    assert "past the 15 degree rule of thumb" in cross["crosswind_verdict"]
    assert any("Crab angle 20.5 degrees" in w for w in cross["warnings"])
    # Half the crosswind needs roughly half the crab, and a heavier
    # model approaches faster so the same crosswind needs less crab
    # and allows more crosswind at 15 degrees.
    assert analyse(wind_ms=2, wind_dir_deg=90)["crab_angle_deg"] == 10.1
    heavy = analyse(bottles=8, wind_ms=4, wind_dir_deg=90)
    assert heavy["crab_angle_deg"] == 14.4
    assert heavy["crab_angle_deg"] < cross["crab_angle_deg"]
    assert heavy["max_crosswind_15deg_ms"] > cross["max_crosswind_15deg_ms"]
    # Direct call agrees with analyse at the same weight and wind.
    direct = crosswind_estimate(r["mass_kg"], crosswind_ms=4.0)
    assert direct["crab_angle_deg"] == cross["crab_angle_deg"]


def test_crosswind_crab_edge_cases():
    from physics import crosswind_estimate
    # Crosswind at or above approach speed cannot hold the track,
    # so no angle or ground speed is reported instead of a fake one.
    blown = analyse(wind_ms=12, wind_dir_deg=90)
    assert blown["crab_angle_deg"] is None
    assert blown["track_ground_speed_kmh"] is None
    assert "cannot hold the runway track" in blown["crosswind_verdict"]
    assert any("cannot hold the runway track" in w
               for w in blown["warnings"])
    for args in [(0, 2), (-1, 2), (3.05, -1), (3.05, float("nan"))]:
        with pytest.raises(ValueError):
            crosswind_estimate(*args)
    with pytest.raises(ValueError):
        crosswind_estimate(3.05, 2, headwind_ms=float("inf"))


def test_endurance_and_still_air_range_default():
    from physics import endurance_estimate
    r = analyse()
    # Assumed 3S 2200 mAh pack, 24.4 Wh, 80 percent usable is
    # 19.5 Wh. Range speed is the best glide speed, 38.3 km/h,
    # drawing 68.5 W electrical at the assumed 65 percent
    # drivetrain efficiency, so 17.1 min and 10.91 km still air.
    assert r["battery_wh"] == 24.4
    assert r["usable_battery_wh"] == 19.5
    assert r["range_speed_kmh"] == r["best_glide_kmh"] == 38.3
    assert r["range_power_w"] == 68.5
    assert r["range_time_min"] == 17.1
    assert r["still_air_range_km"] == 10.91
    assert r["cruise_throttle_pct"] == 19.6
    # Minimum power speed sits below stall for this airframe, so
    # endurance speed is capped at 1.15 x stall, 36.4 km/h, and
    # still buys a little more time than range speed, 17.9 min.
    assert r["endurance_speed_kmh"] == 36.4
    assert r["endurance_power_w"] == 65.4
    assert r["max_endurance_min"] == 17.9
    assert r["max_endurance_min"] > r["range_time_min"]
    assert "below stall" in r["endurance_verdict"]
    # Direct call agrees with analyse at the same weight and thrust.
    direct = endurance_estimate(r["mass_kg"], 28.0)
    assert direct["max_endurance_min"] == r["max_endurance_min"]
    assert direct["still_air_range_km"] == r["still_air_range_km"]


def test_endurance_falls_with_payload_and_scales_with_battery():
    # Power needed grows faster than weight, so payload costs
    # endurance and range hard, and no payload stretches both.
    light = analyse(bottles=0)
    heavy = analyse(bottles=8)
    assert light["max_endurance_min"] == 32.5
    assert light["still_air_range_km"] == 16.23
    assert heavy["max_endurance_min"] == 6.4
    assert heavy["still_air_range_km"] == 5.5
    assert any("Short endurance" in w for w in heavy["warnings"])
    # Double the assumed pack, double the time and range at the
    # same weight, because nothing else in the model changes.
    big = analyse(battery_wh=48.8)
    assert big["max_endurance_min"] == pytest.approx(
        2 * analyse()["max_endurance_min"], abs=0.2)
    assert big["still_air_range_km"] == pytest.approx(
        2 * analyse()["still_air_range_km"], abs=0.02)
    # One motor out still cruises in this model, but needs about
    # double the cruise throttle to hold the same drag.
    one = analyse(right_running=False)
    assert one["max_endurance_min"] == analyse()["max_endurance_min"]
    assert one["cruise_throttle_pct"] == pytest.approx(
        2 * analyse()["cruise_throttle_pct"], abs=0.2)


def test_endurance_edge_cases():
    from physics import endurance_estimate
    # Motors off or too weak to hold level cruise: no endurance
    # or range is reported instead of a fake number, with warning.
    dead = analyse(left_running=False, right_running=False)
    assert dead["max_endurance_min"] is None
    assert dead["still_air_range_km"] is None
    assert dead["cruise_throttle_pct"] is None
    assert any("cannot hold level cruise" in w for w in dead["warnings"])
    weak = endurance_estimate(3.05, 3.0)
    assert weak["max_endurance_min"] is None
    assert "cannot hold level cruise" in weak["endurance_verdict"]
    # An empty assumed pack is honestly zero, not None.
    empty = analyse(battery_wh=0)
    assert empty["max_endurance_min"] == 0.0
    assert empty["still_air_range_km"] == 0.0
    for args in [(0, 28), (-1, 28), (3.05, -1), (3.05, float("nan"))]:
        with pytest.raises(ValueError):
            endurance_estimate(*args)
    with pytest.raises(ValueError):
        endurance_estimate(3.05, 28, battery_wh=-1)
    with pytest.raises(ValueError):
        endurance_estimate(3.05, 28, usable_fraction=0)
    with pytest.raises(ValueError):
        endurance_estimate(3.05, 28, drivetrain_efficiency=1.5)
    with pytest.raises(ValueError):
        analyse(battery_wh=-5)


def test_stall_speed_variants_default():
    from physics import stall_speed_variants
    r = analyse()
    variants = r["stall_speed_variants"]
    # Default mass 3.05 kg, bottle 0.5 kg. Synthetic check: stall
    # speed follows sqrt(weight), so 2.55, 3.05, 3.55 and 4.05 kg
    # give 28.9, 31.6, 34.1 and 36.5 km/h.
    assert [v["label"] for v in variants] == [
        "one bottle less", "current weight",
        "one bottle more", "two bottles more"]
    assert [v["mass_kg"] for v in variants] == [2.55, 3.05, 3.55, 4.05]
    assert [v["stall_kmh"] for v in variants] == [28.9, 31.6, 34.1, 36.5]
    assert [v["stall_change_pct"] for v in variants] == [-8.6, 0.0, 7.9, 15.2]
    # Current variant matches the headline stall speed, and liftoff
    # and approach keep their 1.15 and 1.3 margins at every weight.
    assert variants[1]["stall_kmh"] == r["stall_kmh"]
    for v in variants:
        assert v["liftoff_kmh"] == pytest.approx(1.15 * v["stall_kmh"], abs=0.15)
        assert v["approach_kmh"] == pytest.approx(1.3 * v["stall_kmh"], abs=0.15)
    assert variants[2]["liftoff_kmh"] == 39.3
    assert variants[2]["approach_kmh"] == 44.4
    assert "7.9 percent" in r["stall_weight_verdict"]
    # Direct call agrees with analyse at the same weight.
    direct = stall_speed_variants(3.05, bottle_kg=0.5)
    assert direct["stall_speed_variants"] == variants


def test_stall_speed_variants_scaling_and_edges():
    from physics import stall_speed_variants
    # Square root scaling: quadrupling mass exactly doubles stall
    # speed, doubling mass raises it about 41 percent, not 100.
    base = stall_speed_variants(2.0, bottle_kg=2.0)["stall_speed_variants"]
    by_mass = {v["mass_kg"]: v for v in base}
    assert by_mass[4.0]["stall_kmh"] == pytest.approx(
        1.414 * by_mass[2.0]["stall_kmh"], abs=0.2)
    assert by_mass[4.0]["stall_change_pct"] == pytest.approx(41.4, abs=0.1)
    # Zero bottle weight collapses to the current weight only, and a
    # bottle heavier than the aircraft drops the impossible variant
    # instead of reporting a negative mass.
    assert len(stall_speed_variants(3.05, bottle_kg=0)["stall_speed_variants"]) == 1
    light = stall_speed_variants(0.4, bottle_kg=0.5)["stall_speed_variants"]
    assert all(v["mass_kg"] > 0 for v in light)
    assert light[0]["label"] == "current weight"
    # Heavier setup through analyse shifts every variant up.
    heavy = analyse(bottles=4)
    assert heavy["stall_speed_variants"][1]["stall_kmh"] == heavy["stall_kmh"] == 36.5
    for args in [(0,), (-1,), (3.05, -0.5), (float("nan"),)]:
        with pytest.raises(ValueError):
            stall_speed_variants(*args)


def test_rejected_takeoff_default():
    from physics import rejected_takeoff_estimate
    r = analyse()
    # Default setup: takeoff roll 5.7 m, liftoff ground speed
    # 29.2 km/h into the 2 m/s headwind, one second of reaction
    # travels 8.1 m, braking at mu 0.20 takes 12.7 m, so an
    # abort at liftoff needs 26.5 m of field in total. The
    # reaction distance alone is longer than the takeoff roll,
    # which is the point of the readout.
    assert r["takeoff_roll_m"] == 5.7
    assert r["abort_liftoff_ground_kmh"] == 29.2
    assert r["abort_reaction_s"] == 1.0
    assert r["abort_reaction_distance_m"] == 8.1
    assert r["abort_braking_distance_m"] == 12.7
    assert r["abort_total_distance_m"] == 26.5
    assert "short abort distance" in r["abort_verdict"]
    # Total is roll plus reaction plus braking, no hidden term.
    assert r["abort_total_distance_m"] == pytest.approx(
        r["takeoff_roll_m"] + r["abort_reaction_distance_m"]
        + r["abort_braking_distance_m"], abs=0.15)
    # Direct call at the same mass and headwind agrees on the
    # stopping pieces, computing liftoff from 1.15 x stall.
    direct = rejected_takeoff_estimate(
        3.05, headwind_ms=2.0, takeoff_roll_m=r["takeoff_roll_m"])
    assert direct["abort_braking_distance_m"] == 12.7
    assert direct["abort_total_distance_m"] == 26.5


def test_rejected_takeoff_wind_weight_and_edges():
    from physics import rejected_takeoff_estimate
    # A 3 m/s tailwind more than doubles the abort field to
    # 63.9 m: ground speed at liftoff is 47.2 km/h, reaction
    # 13.1 m, braking 36.0 m, and the verdict says turn around.
    tail = analyse(wind_dir_deg=180, wind_ms=3)
    assert tail["abort_liftoff_ground_kmh"] == 47.2
    assert tail["abort_braking_distance_m"] == 36.0
    assert tail["abort_total_distance_m"] == 63.9
    assert "tailwind abort" in tail["abort_verdict"]
    # Eight bottles needs 69.9 m even into the default headwind.
    heavy = analyse(bottles=8)
    assert heavy["abort_total_distance_m"] == 69.9
    # No brakes: aerodynamic drag alone needs 74.0 m to stop,
    # 87.7 m total, with a field length warning.
    nobrake = analyse(landing_brake_mu=0)
    assert nobrake["abort_braking_distance_m"] == 74.0
    assert nobrake["abort_total_distance_m"] == 87.7
    assert any("Rejected takeoff" in w for w in nobrake["warnings"])
    # Motors off cannot reach liftoff, so no abort total.
    dead = analyse(left_running=False, right_running=False)
    assert dead["abort_total_distance_m"] is None
    assert "cannot reach liftoff" in dead["abort_verdict"]
    # Strong tailwind with no brakes never stops, reported
    # honestly instead of a fake distance, with a warning.
    pushed = analyse(wind_dir_deg=180, wind_ms=8, landing_brake_mu=0)
    assert pushed["abort_braking_distance_m"] is None
    assert pushed["abort_total_distance_m"] is None
    assert any("would not stop" in w for w in pushed["warnings"])
    # Zero reaction time removes exactly that segment.
    instant = rejected_takeoff_estimate(
        3.05, headwind_ms=2.0, takeoff_roll_m=5.7, reaction_s=0)
    assert instant["abort_reaction_distance_m"] == 0.0
    assert instant["abort_total_distance_m"] == 18.4
    with pytest.raises(ValueError):
        rejected_takeoff_estimate(0)
    with pytest.raises(ValueError):
        rejected_takeoff_estimate(3.05, brake_mu=1.5)
    with pytest.raises(ValueError):
        rejected_takeoff_estimate(3.05, reaction_s=-1)
    with pytest.raises(ValueError):
        rejected_takeoff_estimate(3.05, takeoff_roll_m=-1)
    with pytest.raises(ValueError):
        rejected_takeoff_estimate(float("nan"))


def test_one_motor_out_default_and_payload():
    from physics import one_motor_out_estimate
    # Default 3.05 kg, twin 14 N motors: worst case the stronger
    # motor quits and the remaining 14 N is firewalled. Thrust
    # to weight halves to 0.47, climb at 1.3 x stall is 2.37 m/s
    # against 5.16 m/s on both motors at 0.85 throttle, gradient
    # 25.2 percent into the 2 m/s headwind, and a one motor
    # takeoff roll of 10.3 m against 5.7 m on both.
    r = analyse()
    assert r["one_motor_remaining_thrust_n"] == 14.0
    assert r["one_motor_thrust_to_weight"] == 0.47
    assert r["one_motor_climb_ms"] == 2.37
    assert r["one_motor_climb_gradient_pct"] == 25.2
    assert r["one_motor_takeoff_roll_m"] == 10.3
    assert "climbs well on one motor" in r["one_motor_verdict"]
    # Eight bottles at 6.05 kg nearly erases it: 0.16 m/s climb
    # and a 1.2 percent gradient, with a warning, even though
    # both motors together still climb.
    heavy = analyse(bottles=8)
    assert heavy["one_motor_climb_ms"] == 0.16
    assert heavy["one_motor_climb_gradient_pct"] == 1.2
    assert heavy["one_motor_takeoff_roll_m"] == 57.2
    assert "barely climbs on one motor" in heavy["one_motor_verdict"]
    assert any("One motor out climb gradient" in w
               for w in heavy["warnings"])
    # Worst case means the weaker motor remains: 10 N and 14 N
    # motors leave 10 N, not the average and not the stronger.
    asym = one_motor_out_estimate(3.05, 10.0, 14.0, headwind_ms=2.0)
    assert asym["one_motor_remaining_thrust_n"] == 10.0
    assert asym["one_motor_climb_ms"] == 1.23
    assert asym["one_motor_climb_gradient_pct"] == 13.1
    assert asym["one_motor_takeoff_roll_m"] == 15.6
    # Tailwind does not change climb rate, it flattens the
    # gradient over the ground and stretches the roll.
    tail = one_motor_out_estimate(3.05, 14.0, 14.0, headwind_ms=-3.0)
    assert tail["one_motor_climb_ms"] == 2.37
    assert tail["one_motor_climb_gradient_pct"] == 16.5
    assert tail["one_motor_takeoff_roll_m"] == 27.0


def test_one_motor_out_edge_cases():
    from physics import one_motor_out_estimate
    # Heavy enough and one motor cannot hold height: negative
    # climb, no gradient, verdict says land ahead.
    sinking = one_motor_out_estimate(8.0, 14.0, 14.0, headwind_ms=2.0)
    assert sinking["one_motor_climb_ms"] == -0.67
    assert sinking["one_motor_climb_gradient_pct"] is None
    assert "cannot hold height" in sinking["one_motor_verdict"]
    # No remaining thrust is a glider, no roll invented.
    dead = one_motor_out_estimate(3.05, 0.0, 14.0, headwind_ms=2.0)
    assert dead["one_motor_remaining_thrust_n"] == 0.0
    assert dead["one_motor_climb_ms"] == -1.62
    assert dead["one_motor_takeoff_roll_m"] is None
    assert "glider" in dead["one_motor_verdict"]
    with pytest.raises(ValueError):
        one_motor_out_estimate(0, 14.0, 14.0)
    with pytest.raises(ValueError):
        one_motor_out_estimate(3.05, -1.0, 14.0)
    with pytest.raises(ValueError):
        one_motor_out_estimate(3.05, float("nan"), 14.0)


def test_wind_glide_speed_default_and_headwind():
    from physics import wind_glide_estimate
    # Default 2 m/s headwind from 100 m: still air best glide is
    # 38.3 km/h and reaches 578.8 m over the ground, but flying
    # 40.4 km/h improves the ground ratio to 5.82 and reaches
    # 582.5 m in 63.9 s, a gain of 3.7 m, about 0.6 percent.
    # The scan floor is 1.1 x stall, 34.8 km/h, and the cap is
    # 2 x still air best glide, 76.5 km/h, neither bound active.
    r = analyse()
    assert r["wind_glide_speed_kmh"] == 40.4
    assert r["wind_glide_speed_kmh"] > r["best_glide_kmh"] == 38.3
    assert r["wind_glide_ground_ratio"] == 5.82
    assert r["wind_glide_range_ground_m"] == 582.5
    assert r["wind_glide_time_s"] == 63.9
    assert r["wind_glide_sink_ms"] == 1.57
    assert r["wind_glide_baseline_range_m"] == r["glide_range_ground_m"] == 578.8
    assert r["wind_glide_gain_m"] == 3.7
    assert r["wind_glide_gain_pct"] == 0.6
    assert r["wind_glide_min_speed_kmh"] == 34.8
    assert r["wind_glide_max_speed_kmh"] == 76.5
    assert r["wind_glide_at_bound"] is None
    assert "fly faster" in r["wind_glide_verdict"]
    # Range is ground ratio times altitude, gain is range minus
    # the baseline at still air best glide speed in the same wind.
    assert r["wind_glide_range_ground_m"] == pytest.approx(
        100 * r["wind_glide_ground_ratio"], abs=0.5)
    assert r["wind_glide_gain_m"] == pytest.approx(
        r["wind_glide_range_ground_m"]
        - r["wind_glide_baseline_range_m"], abs=0.15)
    # An 8 m/s headwind is where speed to fly really pays:
    # 53.4 km/h reaches 262.9 m against 171.6 m at still air
    # best glide speed, a gain of 91.4 m, about 53.3 percent,
    # at the cost of time aloft, 39.6 s.
    strong = analyse(wind_ms=8, wind_dir_deg=0)
    assert strong["wind_glide_speed_kmh"] == 53.4
    assert strong["wind_glide_ground_ratio"] == 2.63
    assert strong["wind_glide_range_ground_m"] == 262.9
    assert strong["wind_glide_baseline_range_m"] == 171.6
    assert strong["wind_glide_gain_m"] == 91.4
    assert strong["wind_glide_gain_pct"] == 53.3
    assert strong["wind_glide_time_s"] == 39.6
    # Heavier payload shifts every speed up with the square root
    # of weight, same 8 m/s headwind optimum at 66.1 km/h.
    heavy = wind_glide_estimate(6.05, altitude_m=100.0, headwind_ms=8.0)
    assert heavy["wind_glide_speed_kmh"] == 66.1
    assert heavy["wind_glide_range_ground_m"] == 368.5
    assert heavy["wind_glide_gain_m"] == 39.5
    # Direct call agrees with analyse at the same weight and wind.
    direct = wind_glide_estimate(r["mass_kg"], altitude_m=100.0,
                                 headwind_ms=2.0)
    assert direct["wind_glide_speed_kmh"] == r["wind_glide_speed_kmh"]
    assert direct["wind_glide_range_ground_m"] == \
        r["wind_glide_range_ground_m"]


def test_wind_glide_speed_tailwind_and_calm():
    from physics import wind_glide_estimate
    # A 4 m/s tailwind flips the advice: fly slower, 35.6 km/h,
    # ground ratio 9.96, reaching 996.0 m against 986.0 m at
    # still air best glide speed, a gain of 10.0 m, and stay up
    # longer, 72.3 s, because sink is lower at the slower speed.
    tail = analyse(wind_ms=4, wind_dir_deg=180)
    assert tail["wind_glide_speed_kmh"] == 35.6
    assert tail["wind_glide_speed_kmh"] < tail["best_glide_kmh"]
    assert tail["wind_glide_ground_ratio"] == 9.96
    assert tail["wind_glide_range_ground_m"] == 996.0
    assert tail["wind_glide_baseline_range_m"] == 986.0
    assert tail["wind_glide_gain_m"] == 10.0
    assert tail["wind_glide_gain_pct"] == 1.0
    assert tail["wind_glide_time_s"] == 72.3
    assert tail["wind_glide_at_bound"] is None
    assert "fly slower" in tail["wind_glide_verdict"]
    # An 8 m/s tailwind wants a speed below the safe floor, so
    # the optimum sits at the 1.1 x stall floor, 34.8 km/h, and
    # the verdict says the bound is active instead of quietly
    # reporting a near stall speed.
    floored = wind_glide_estimate(3.05, altitude_m=100.0,
                                  headwind_ms=-8.0)
    assert floored["wind_glide_speed_kmh"] == \
        floored["wind_glide_min_speed_kmh"] == 34.8
    assert floored["wind_glide_at_bound"] == "floor"
    assert floored["wind_glide_range_ground_m"] == 1288.4
    assert floored["wind_glide_gain_m"] == 31.0
    assert "1.1 x stall floor" in floored["wind_glide_verdict"]
    # Calm air recovers the still air answer exactly: 38.3 km/h,
    # ratio 7.14, 714.5 m, and zero gain, not negative zero.
    calm = wind_glide_estimate(3.05, altitude_m=100.0, headwind_ms=0.0)
    assert calm["wind_glide_speed_kmh"] == 38.3
    assert calm["wind_glide_ground_ratio"] == 7.14
    assert calm["wind_glide_range_ground_m"] == 714.5
    assert calm["wind_glide_gain_m"] == 0.0
    assert calm["wind_glide_gain_pct"] == 0.0
    assert "light wind" in calm["wind_glide_verdict"]


def test_wind_glide_speed_edge_cases():
    from physics import wind_glide_estimate
    # A 12 m/s headwind beats still air best glide ground speed,
    # baseline range is negative 99.9 m, but flying 68.9 km/h
    # still reaches 142.5 m. Gain is reported in metres only,
    # no percent of a negative baseline, and the warning now
    # names the faster speed instead of calling it unreachable.
    rescued = analyse(wind_ms=12, wind_dir_deg=0)
    assert rescued["wind_glide_speed_kmh"] == 68.9
    assert rescued["wind_glide_range_ground_m"] == 142.5
    assert rescued["wind_glide_baseline_range_m"] == -99.9
    assert rescued["wind_glide_gain_m"] == 242.4
    assert rescued["wind_glide_gain_pct"] is None
    assert any("68.9 km/h instead reaches about 142.5 m" in w
               for w in rescued["warnings"])
    # A 20 m/s headwind pushes the optimum onto the scan cap,
    # 76.5 km/h, barely positive at 6.2 m, and says so.
    capped = wind_glide_estimate(3.05, altitude_m=100.0,
                                 headwind_ms=20.0)
    assert capped["wind_glide_speed_kmh"] == \
        capped["wind_glide_max_speed_kmh"] == 76.5
    assert capped["wind_glide_at_bound"] == "cap"
    assert capped["wind_glide_range_ground_m"] == 6.2
    assert "scan cap" in capped["wind_glide_verdict"]
    # A 22 m/s headwind beats even the cap speed, so no speed,
    # ratio, range, time or gain is reported instead of a fake
    # positive number, with a warning through analyse.
    blown = wind_glide_estimate(3.05, altitude_m=100.0,
                                headwind_ms=22.0)
    assert blown["wind_glide_speed_kmh"] is None
    assert blown["wind_glide_ground_ratio"] is None
    assert blown["wind_glide_range_ground_m"] is None
    assert blown["wind_glide_time_s"] is None
    assert blown["wind_glide_gain_m"] is None
    assert blown["wind_glide_gain_pct"] is None
    assert blown["wind_glide_baseline_range_m"] == -778.6
    assert "no positive ground range" in blown["wind_glide_verdict"]
    blown_r = analyse(wind_ms=22, wind_dir_deg=0)
    assert blown_r["wind_glide_range_ground_m"] is None
    assert any("cannot make positive ground range" in w
               for w in blown_r["warnings"])
    # Zero altitude is honestly zero range and time at any speed,
    # with the speed to fly still shown and no gain percent.
    ground = wind_glide_estimate(3.05, altitude_m=0.0, headwind_ms=2.0)
    assert ground["wind_glide_speed_kmh"] == 40.4
    assert ground["wind_glide_range_ground_m"] == 0.0
    assert ground["wind_glide_time_s"] == 0.0
    assert ground["wind_glide_gain_m"] == 0.0
    assert ground["wind_glide_gain_pct"] is None
    assert "no altitude" in ground["wind_glide_verdict"]
    for args in [(0,), (-1,), (float("nan"),)]:
        with pytest.raises(ValueError):
            wind_glide_estimate(*args)
    with pytest.raises(ValueError):
        wind_glide_estimate(3.05, altitude_m=-10)
    with pytest.raises(ValueError):
        wind_glide_estimate(3.05, headwind_ms=float("inf"))
