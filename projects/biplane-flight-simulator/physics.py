"""Educational RC biplane model. Original code, simplified physics.

Assumptions stated plainly: sea level air, fixed wing area and CLmax,
static thrust scaled by throttle with a simple speed falloff, rolling
friction on grass, no ground effect model, no propeller slipstream model.
Good for learning tradeoffs, not for certifying a real aircraft.
"""
import math

RHO = 1.225          # kg/m3 sea level
G = 9.81
WING_AREA = 0.55     # m2, both wings combined, typical RC biplane
CL_MAX = 1.15
CD0 = 0.055          # draggy biplane with struts and fixed gear
OSWALD_E = 0.65
ASPECT_RATIO = 5.5
AIRFRAME_KG = 1.6
MU_ROLL = 0.06       # grass


def best_glide(mass_kg, altitude_m=100.0, headwind_ms=0.0):
    """Engine-out best glide from the drag polar CD = CD0 + k x CL^2.

    Best glide (max lift to drag) sits at CL = sqrt(CD0 / k), where
    parasite and induced drag are equal. Weight does not change the
    glide ratio or the still-air range from a given altitude, it only
    raises the speed flown and the sink rate, so a heavier model
    arrives sooner at about the same spot. Estimate only: fixed drag
    polar constants, no propeller drag from a stopped or windmilling
    prop, no turns, and the wind-adjusted range holds the current
    heading and wind component all the way down.
    """
    for name, v in [("mass_kg", mass_kg), ("altitude_m", altitude_m),
                    ("headwind_ms", headwind_ms)]:
        if v is None or not isinstance(v, (int, float)) or \
                math.isnan(v) or math.isinf(v):
            raise ValueError(f"{name} must be a finite number")
    if mass_kg <= 0:
        raise ValueError("mass_kg must be > 0")
    if altitude_m < 0:
        raise ValueError("altitude_m must be >= 0")
    k = 1.0 / (math.pi * ASPECT_RATIO * OSWALD_E)
    cl_best = math.sqrt(CD0 / k)
    cd_best = 2.0 * CD0
    glide_ratio = cl_best / cd_best
    weight_n = mass_kg * G
    speed_ms = math.sqrt(2 * weight_n / (RHO * WING_AREA * cl_best))
    glide_angle_rad = math.atan(1.0 / glide_ratio)
    sink_ms = speed_ms * math.sin(glide_angle_rad)
    horizontal_ms = speed_ms * math.cos(glide_angle_rad)
    time_s = altitude_m / sink_ms if sink_ms > 0 else 0.0
    still_air_range_m = altitude_m * glide_ratio
    ground_speed_ms = horizontal_ms - headwind_ms
    # Signed on purpose: a headwind stronger than the glide horizontal
    # speed means the model drifts backwards over the ground.
    ground_range_m = ground_speed_ms * time_s
    if altitude_m == 0:
        verdict = "no altitude to trade, glide range is zero"
    elif ground_speed_ms <= 0:
        verdict = ("headwind matches or beats glide horizontal speed, "
                   "it drifts backwards over the ground, turn downwind "
                   "or land into wind short")
    elif glide_ratio < 6:
        verdict = "poor glide ratio, pick a landing spot close by"
    elif glide_ratio < 9:
        verdict = ("modest glide ratio, typical of a draggy biplane, "
                   "plan the landing spot early")
    else:
        verdict = "good glide ratio for a biplane"
    return {
        "best_glide_kmh": round(speed_ms * 3.6, 1),
        "max_glide_ratio": round(glide_ratio, 2),
        "glide_sink_ms": round(sink_ms, 2),
        "glide_time_s": round(time_s, 1),
        "glide_range_still_air_m": round(still_air_range_m, 1),
        "glide_range_ground_m": round(ground_range_m, 1),
        "glide_verdict": verdict,
    }


def banked_turn(mass_kg, bank_angle_deg=30.0):
    """Banked turn stall speed, radius and rate from load factor.

    In a level banked turn the wing must produce lift equal to
    weight divided by cos(bank), so load factor is 1 / cos(bank)
    and stall speed rises with the square root of load factor.
    That is why a steep turn flown at a comfortable straight flight
    speed can stall and drop a wing. The turn speed reported here
    keeps the same 1.3 margin over the banked stall speed that the
    climb estimate keeps over the straight stall speed, and radius
    and rate follow from that speed: radius is speed squared over
    g tan(bank). Estimate only: level turn, sea level air, fixed
    CLmax, no extra drag or power limit, so a real steep turn also
    needs throttle to hold height. Bank is capped at 75 degrees,
    past which load factor passes 3.8 and this simple model is not
    a useful guide for a model biplane.
    """
    for name, v in [("mass_kg", mass_kg), ("bank_angle_deg", bank_angle_deg)]:
        if v is None or not isinstance(v, (int, float)) or \
                math.isnan(v) or math.isinf(v):
            raise ValueError(f"{name} must be a finite number")
    if mass_kg <= 0:
        raise ValueError("mass_kg must be > 0")
    if not 0 <= bank_angle_deg <= 75:
        raise ValueError("bank_angle_deg must be between 0 and 75")
    weight_n = mass_kg * G
    stall_ms = math.sqrt(2 * weight_n / (RHO * WING_AREA * CL_MAX))
    load_factor = 1.0 / math.cos(math.radians(bank_angle_deg))
    turn_stall_ms = stall_ms * math.sqrt(load_factor)
    turn_speed_ms = 1.3 * turn_stall_ms
    if bank_angle_deg == 0:
        radius_m = None
        rate_deg_s = 0.0
        time_180_s = None
        verdict = "wings level, no turn, stall speed is the straight flight value"
    else:
        radius_m = turn_speed_ms ** 2 / (G * math.tan(math.radians(bank_angle_deg)))
        rate_deg_s = math.degrees(turn_speed_ms / radius_m)
        time_180_s = 180.0 / rate_deg_s
        if bank_angle_deg < 20:
            verdict = "gentle bank, stall speed barely rises, wide easy turn"
        elif bank_angle_deg < 40:
            verdict = ("moderate bank, fly the higher turn speed to keep "
                       "the same stall margin as straight flight")
        elif bank_angle_deg < 60:
            verdict = ("steep bank, stall speed is well above the straight "
                       "value, add speed and throttle before turning")
        else:
            verdict = ("very steep bank, load factor and stall speed climb "
                       "fast, easy to stall and drop a wing at pattern speed")
    return {
        "bank_angle_deg": bank_angle_deg,
        "load_factor_g": round(load_factor, 2),
        "turn_stall_kmh": round(turn_stall_ms * 3.6, 1),
        "turn_speed_kmh": round(turn_speed_ms * 3.6, 1),
        "turn_radius_m": None if radius_m is None else round(radius_m, 1),
        "turn_rate_deg_s": round(rate_deg_s, 1),
        "turn_time_180_s": None if time_180_s is None else round(time_180_s, 1),
        "turn_verdict": verdict,
    }


def landing_estimate(mass_kg, headwind_ms=0.0, brake_mu=0.20):
    """Landing distance over a 15 m obstacle, approach to full stop.

    Approach is flown at 1.3 x stall, the same margin the climb
    estimate uses, and touchdown at 1.15 x stall, matching liftoff.
    The air segment descends from 15 m at the glide angle the drag
    polar gives at approach speed, so most of the total is usually
    air distance, not roll: a 15 m obstacle is tree height for a
    model, and a draggy biplane glides down from it at about 7 to 1.
    The ground roll is integrated in small steps with braking and
    rolling friction (brake_mu times weight) plus aerodynamic drag
    at a fixed ground attitude drag coefficient, because drag help
    fades as speed drops while friction does not. Headwind shortens
    both segments, a tailwind stretches both, and the signed drag
    term means a strong tailwind can even push the model along.
    Estimate only: no flare float, which adds distance, no ground
    effect, flat grass, and brake_mu is a guess for grass and wheel
    brakes, so treat the roll as a planning number, not a promise.
    """
    for name, v in [("mass_kg", mass_kg), ("headwind_ms", headwind_ms),
                    ("brake_mu", brake_mu)]:
        if v is None or not isinstance(v, (int, float)) or \
                math.isnan(v) or math.isinf(v):
            raise ValueError(f"{name} must be a finite number")
    if mass_kg <= 0:
        raise ValueError("mass_kg must be > 0")
    if not 0 <= brake_mu <= 1:
        raise ValueError("brake_mu must be between 0 and 1")
    weight_n = mass_kg * G
    stall_ms = math.sqrt(2 * weight_n / (RHO * WING_AREA * CL_MAX))
    approach_ms = 1.3 * stall_ms
    touchdown_ms = 1.15 * stall_ms
    # Glide angle at approach speed from the same drag polar.
    cl_app = 2 * weight_n / (RHO * approach_ms ** 2 * WING_AREA)
    cd_app = CD0 + cl_app ** 2 / (math.pi * ASPECT_RATIO * OSWALD_E)
    glide_angle = math.atan(cd_app / cl_app)
    sink_ms = approach_ms * math.sin(glide_angle)
    air_time_s = 15.0 / sink_ms
    air_distance_m = max(0.0, (approach_ms * math.cos(glide_angle)
                               - headwind_ms) * air_time_s)
    # Ground roll integration. Airspeed is ground speed plus
    # headwind, and drag is signed so a tailwind faster than the
    # model pushes instead of braking.
    ground_ms = max(0.0, touchdown_ms - headwind_ms)
    touchdown_ground_ms = ground_ms
    cd_ground = 0.10
    roll_m = 0.0
    dt = 0.01
    steps = 0
    # If the tailwind push at a standstill already beats friction,
    # the model never stops, it gets pushed along. Report that
    # instead of integrating toward an equilibrium it never reaches.
    rest_drag_n = 0.5 * RHO * WING_AREA * cd_ground * \
        headwind_ms * abs(headwind_ms)
    if brake_mu * weight_n + rest_drag_n <= 0:
        roll_m = None
    while roll_m is not None and ground_ms > 0.01 and steps < 200000:
        air_ms = ground_ms + headwind_ms
        drag_n = 0.5 * RHO * WING_AREA * cd_ground * air_ms * abs(air_ms)
        decel = (brake_mu * weight_n + drag_n) / mass_kg
        if decel <= 0:
            roll_m = None
            break
        ground_ms = max(0.0, ground_ms - decel * dt)
        roll_m += ground_ms * dt
        steps += 1
    if roll_m is not None and ground_ms > 0.01:
        roll_m = None
    if roll_m is None:
        verdict = ("tailwind push beats braking friction at this brake "
                   "setting, it will not stop on its own, land into wind")
        total_m = None
    else:
        total_m = air_distance_m + roll_m
        if headwind_ms < -2:
            verdict = ("tailwind landing, ground speed at touchdown is "
                       "high and both segments stretch, turn around if "
                       "you can")
        elif roll_m < 15:
            verdict = ("short ground roll, the air segment over the "
                       "obstacle is most of the total distance")
        elif roll_m < 30:
            verdict = "moderate ground roll, plan the touchdown point early"
        else:
            verdict = ("long ground roll, heavy or fast at touchdown, "
                       "use the whole field and brake gently")
    return {
        "approach_kmh": round(approach_ms * 3.6, 1),
        "touchdown_kmh": round(touchdown_ms * 3.6, 1),
        "touchdown_ground_kmh": round(touchdown_ground_ms * 3.6, 1),
        "landing_air_distance_m": round(air_distance_m, 1),
        "landing_roll_m": None if roll_m is None else round(roll_m, 1),
        "landing_total_m": None if total_m is None else round(total_m, 1),
        "landing_verdict": verdict,
    }


def ceiling_estimate(mass_kg, thrust_n, max_altitude_m=3000.0,
                     service_climb_ms=0.5):
    """Service and absolute ceiling style estimate from excess power.

    Climb rate at altitude uses the same excess power method as
    analyse, flown at 1.3 x stall. Thinner air raises true stall
    and climb speed by 1 over sqrt(density ratio), dynamic pressure
    at that speed is unchanged so drag is unchanged, but propeller
    thrust is scaled by the density ratio and the speed falloff
    uses true speed, so excess power shrinks until climb fades.
    Density follows exp(-h / 8500), the same scale height style
    approximation used elsewhere in this portfolio. The service
    ceiling is where climb falls to service_climb_ms (0.5 m/s,
    about the 100 ft/min convention), and the absolute ceiling is
    where it reaches zero, both found by bisection.

    The search stops at max_altitude_m on purpose. A light model
    with strong motors extrapolates to absurd altitudes in this
    simple model, and battery endurance, motor cooling, radio
    range, visibility, and airspace rules all bite long before
    physics does. Above the cap the honest answer is above the
    cap, with the climb rate at the cap shown, not a fake precise
    ceiling. Estimate only, not a clearance to fly high.
    """
    for name, v in [("mass_kg", mass_kg), ("thrust_n", thrust_n),
                    ("max_altitude_m", max_altitude_m),
                    ("service_climb_ms", service_climb_ms)]:
        if v is None or not isinstance(v, (int, float)) or \
                math.isnan(v) or math.isinf(v):
            raise ValueError(f"{name} must be a finite number")
    if mass_kg <= 0:
        raise ValueError("mass_kg must be > 0")
    if thrust_n < 0:
        raise ValueError("thrust_n must be >= 0")
    if max_altitude_m <= 0:
        raise ValueError("max_altitude_m must be > 0")
    if service_climb_ms < 0:
        raise ValueError("service_climb_ms must be >= 0")
    weight_n = mass_kg * G
    stall_ms = math.sqrt(2 * weight_n / (RHO * WING_AREA * CL_MAX))
    v_climb_sea = 1.3 * stall_ms
    cl = 2 * weight_n / (RHO * v_climb_sea ** 2 * WING_AREA)
    cd = CD0 + cl ** 2 / (math.pi * ASPECT_RATIO * OSWALD_E)
    drag_n = 0.5 * RHO * v_climb_sea ** 2 * WING_AREA * cd

    def climb_at(altitude_m):
        sigma = math.exp(-altitude_m / 8500.0)
        v_true = v_climb_sea / math.sqrt(sigma)
        thrust = sigma * thrust_n * max(0.0, 1.0 - v_true / 45.0)
        return (thrust - drag_n) * v_true / weight_n

    def altitude_for(target_ms):
        # Climb falls with altitude in this model, so bisection on
        # the bracket is safe once the cap value is below target.
        if climb_at(0.0) <= target_ms:
            return 0.0
        if climb_at(max_altitude_m) > target_ms:
            return None
        lo, hi = 0.0, float(max_altitude_m)
        for _ in range(60):
            mid = (lo + hi) / 2
            if climb_at(mid) > target_ms:
                lo = mid
            else:
                hi = mid
        return round((lo + hi) / 2)

    sea_climb = climb_at(0.0)
    cap_climb = climb_at(max_altitude_m)
    if sea_climb <= 0:
        service_ceiling = None
        absolute_ceiling = None
        verdict = ("cannot climb at sea level at this weight and "
                   "thrust, so there is no ceiling to report")
    else:
        service_ceiling = altitude_for(service_climb_ms)
        absolute_ceiling = altitude_for(0.0)
        if service_ceiling is None:
            verdict = (f"still climbing at {cap_climb:.2f} m/s at the "
                       f"{max_altitude_m:.0f} m model cap, so the service "
                       "ceiling is above the cap and not reported as a "
                       "fake precise number")
        elif service_ceiling == 0:
            verdict = ("climb at sea level is already at or below the "
                       "service climb rate, so the service ceiling is "
                       "effectively the ground")
        elif service_ceiling < 500:
            verdict = ("low service ceiling, climb fades quickly with "
                       "altitude at this weight and thrust")
        else:
            verdict = ("service ceiling inside the model cap, climb "
                       "fades to the service rate there")
    return {
        "sea_level_climb_ms": round(sea_climb, 2),
        "service_ceiling_m": service_ceiling,
        "absolute_ceiling_m": absolute_ceiling,
        "ceiling_model_cap_m": max_altitude_m,
        "climb_at_ceiling_cap_ms": round(cap_climb, 2),
        "service_climb_ms": service_climb_ms,
        "ceiling_verdict": verdict,
    }


def crosswind_estimate(mass_kg, crosswind_ms=0.0, headwind_ms=0.0):
    """Crab angle needed to hold the runway track on approach.

    A crosswind pushes the model sideways, so the nose must point
    into the wind by the crab angle, asin(crosswind over approach
    airspeed), for the ground track to stay on the runway line.
    Approach speed here is 1.3 x stall, the same margin the landing
    estimate uses, which is why a slow model needs a big crab in a
    crosswind a faster airplane would shrug off: the angle depends
    on crosswind as a fraction of approach speed, not on the
    crosswind alone. Ground speed along the track is what is left
    of approach speed after the crab, minus the headwind component.
    The 15 degree reference is a rule of thumb for a comfortable
    crab in a model, not a published limit for this airframe, and
    the maximum crosswind at that crab is reported so the trade is
    visible before flying. If the crosswind matches or beats
    approach speed the model cannot hold the track at all, and no
    angle is reported instead of a fake one. Estimate only: steady
    wind, no gust correction, and the de-crab or slip at touchdown
    is pilot technique this model does not score.
    """
    for name, v in [("mass_kg", mass_kg), ("crosswind_ms", crosswind_ms),
                    ("headwind_ms", headwind_ms)]:
        if v is None or not isinstance(v, (int, float)) or \
                math.isnan(v) or math.isinf(v):
            raise ValueError(f"{name} must be a finite number")
    if mass_kg <= 0:
        raise ValueError("mass_kg must be > 0")
    if crosswind_ms < 0:
        raise ValueError("crosswind_ms must be >= 0")
    weight_n = mass_kg * G
    stall_ms = math.sqrt(2 * weight_n / (RHO * WING_AREA * CL_MAX))
    approach_ms = 1.3 * stall_ms
    max_crosswind_15_ms = approach_ms * math.sin(math.radians(15.0))
    if crosswind_ms >= approach_ms:
        crab_deg = None
        track_ground_ms = None
        verdict = ("crosswind matches or beats approach speed, the model "
                   "cannot hold the runway track, do not fly or land "
                   "across the wind")
    else:
        crab_deg = math.degrees(math.asin(crosswind_ms / approach_ms))
        track_ground_ms = math.sqrt(approach_ms ** 2 - crosswind_ms ** 2) \
            - headwind_ms
        if crab_deg < 5:
            verdict = "small crab angle, easy to hold the runway track"
        elif crab_deg < 10:
            verdict = ("noticeable crab angle, point the nose into the "
                       "wind and expect drift if you do not")
        elif crab_deg <= 15:
            verdict = ("large crab angle near the 15 degree rule of "
                       "thumb, touchdown alignment will take care")
        else:
            verdict = ("crab angle past the 15 degree rule of thumb, "
                       "this crosswind is a lot for a slow model, "
                       "consider waiting or using a cross runway")
    return {
        "crosswind_ms": round(crosswind_ms, 1),
        "crab_angle_deg": None if crab_deg is None else round(crab_deg, 1),
        "crab_approach_kmh": round(approach_ms * 3.6, 1),
        "track_ground_speed_kmh": (None if track_ground_ms is None
                                   else round(track_ground_ms * 3.6, 1)),
        "max_crosswind_15deg_ms": round(max_crosswind_15_ms, 1),
        "crosswind_verdict": verdict,
    }


def analyse(bottles=2, bottle_kg=0.5, thrust_left_n=14.0, thrust_right_n=14.0,
            electronics_kg=0.45, electronics_pos_cm=0.0,
            left_running=True, right_running=True,
            wind_ms=2.0, wind_dir_deg=0.0, gust_ms=1.0,
            elevator_trim_deg=0.0, throttle=0.85, glide_altitude_m=100.0,
            bank_angle_deg=30.0, landing_brake_mu=0.20):
    """wind_dir_deg: 0 = headwind, 180 = tailwind, 90 = crosswind.
    electronics_pos_cm: offset from ideal CG, positive = aft."""
    for name, v in [("bottles", bottles), ("bottle_kg", bottle_kg),
                    ("thrust_left_n", thrust_left_n), ("thrust_right_n", thrust_right_n),
                    ("electronics_kg", electronics_kg), ("wind_ms", wind_ms),
                    ("gust_ms", gust_ms), ("throttle", throttle),
                    ("glide_altitude_m", glide_altitude_m),
                    ("bank_angle_deg", bank_angle_deg),
                    ("landing_brake_mu", landing_brake_mu)]:
        if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) or v < 0:
            raise ValueError(f"{name} must be a finite number >= 0")
    throttle = min(throttle, 1.0)
    payload_kg = bottles * bottle_kg
    mass = AIRFRAME_KG + payload_kg + electronics_kg
    weight_n = mass * G
    thrust_n = throttle * ((thrust_left_n if left_running else 0.0) +
                           (thrust_right_n if right_running else 0.0))
    tw = thrust_n / weight_n
    wing_loading = weight_n / WING_AREA           # N/m2
    stall_ms = math.sqrt(2 * weight_n / (RHO * WING_AREA * CL_MAX))
    # Elevator trim shifts usable CL at rotation a little, capped.
    trim_factor = max(0.85, min(1.10, 1.0 + 0.012 * elevator_trim_deg))
    liftoff_ms = 1.15 * stall_ms / math.sqrt(trim_factor)
    headwind = wind_ms * math.cos(math.radians(wind_dir_deg))
    crosswind = abs(wind_ms * math.sin(math.radians(wind_dir_deg)))
    ground_liftoff = max(0.0, liftoff_ms - headwind)
    # Takeoff roll: average acceleration with thrust falloff and rolling friction.
    warnings = []
    if thrust_n <= MU_ROLL * weight_n:
        roll_m = None
        warnings.append("Thrust cannot overcome rolling friction. It will not move.")
    else:
        a_avg = (0.82 * thrust_n - MU_ROLL * weight_n) / mass
        roll_m = ground_liftoff ** 2 / (2 * a_avg) if a_avg > 0 else None
        if roll_m is None:
            warnings.append("Acceleration too low for takeoff.")
    # Climb at 1.3 x stall, excess power method.
    v_climb = 1.3 * stall_ms
    cl = 2 * weight_n / (RHO * v_climb ** 2 * WING_AREA)
    cd = CD0 + cl ** 2 / (math.pi * ASPECT_RATIO * OSWALD_E)
    drag_n = 0.5 * RHO * v_climb ** 2 * WING_AREA * cd
    thrust_at_climb = thrust_n * max(0.0, 1.0 - v_climb / 45.0)
    climb_ms = (thrust_at_climb - drag_n) * v_climb / weight_n
    # Climb gradient: height gained per distance travelled over the
    # ground, which is what decides whether trees at the end of the
    # field are a problem. Climb rate alone does not answer that,
    # because a fast climb at high ground speed can still be shallow.
    # Headwind steepens the gradient over the ground without changing
    # climb rate at all. Estimate only: it holds the 1.3 x stall climb
    # speed and ignores the rotation and acceleration transition after
    # liftoff, so real obstacle clearance will be a bit worse.
    climb_ground_ms = v_climb - headwind
    if climb_ms <= 0:
        climb_gradient_pct = None
        climb_angle_deg = None
        clear_15m_m = None
        climb_gradient_verdict = ("cannot climb at this weight and thrust, "
                                  "obstacle clearance is not available")
    elif climb_ground_ms <= 0.5:
        climb_gradient_pct = None
        climb_angle_deg = None
        clear_15m_m = None
        climb_gradient_verdict = ("headwind nearly matches climb airspeed, so it "
                                  "climbs almost straight up over the ground and "
                                  "a ground gradient is not meaningful")
    else:
        gradient = climb_ms / climb_ground_ms
        climb_gradient_pct = round(100 * gradient, 1)
        climb_angle_deg = round(math.degrees(math.atan(gradient)), 1)
        clear_15m_m = (None if roll_m is None
                       else round(roll_m + 15.0 / gradient, 1))
        if climb_gradient_pct < 5:
            climb_gradient_verdict = ("shallow climb gradient, obstacle risk at "
                                      "the end of the field, lighten the payload "
                                      "or use more throttle")
        elif climb_gradient_pct < 10:
            climb_gradient_verdict = "modest climb gradient, plan obstacle clearance"
        elif climb_gradient_pct < 25:
            climb_gradient_verdict = "steep climb gradient, obstacles clear quickly"
        else:
            climb_gradient_verdict = ("very steep climb gradient for a model, "
                                      "typical of a light airframe with strong thrust")
    # Engine-out glide from the chosen start altitude, same heading,
    # so the current headwind component shortens the ground range.
    glide = best_glide(mass, altitude_m=glide_altitude_m,
                       headwind_ms=headwind)
    # Banked turn at the chosen bank angle: stall speed rises with
    # load factor, which is the trap in a steep low turn to final.
    turn = banked_turn(mass, bank_angle_deg=bank_angle_deg)
    # Landing over a 15 m obstacle on the current heading, so the
    # same headwind component helps or hurts the landing too.
    landing = landing_estimate(mass, headwind_ms=headwind,
                               brake_mu=landing_brake_mu)
    # Ceiling from the same excess power climb, with thrust at the
    # current throttle and motor state, capped where the simple
    # model stops being believable for a model aircraft.
    ceiling = ceiling_estimate(mass, thrust_n)
    # Crab angle to hold the runway track on approach in the
    # current crosswind component, at the 1.3 x stall approach speed.
    crosswind_est = crosswind_estimate(mass, crosswind_ms=crosswind,
                                       headwind_ms=headwind)
    # CG stability: electronics offset moves CG, aft is worse.
    cg_shift_cm = electronics_kg * electronics_pos_cm / mass
    if cg_shift_cm > 2.5:
        stability = "unstable, CG too far aft"
        warnings.append("CG too far aft. Pitch stability is poor, move electronics forward.")
    elif cg_shift_cm > 1.2:
        stability = "touchy, aft CG"
        warnings.append("Aft CG. Elevator will feel sensitive.")
    elif cg_shift_cm < -2.5:
        stability = "nose heavy"
        warnings.append("Nose heavy. Needs lots of up trim and lands fast.")
    else:
        stability = "stable"
    motor_out = left_running != right_running
    yaw = None
    if motor_out:
        live = thrust_left_n if left_running else thrust_right_n
        yaw = f"Motor out: {throttle * live:.1f} N off center, expect yaw toward the dead motor. Rudder into the live motor."
        warnings.append(yaw)
    if not left_running and not right_running:
        warnings.append("Both motors off. This is a glider with a short future.")
    if tw < 0.35:
        warnings.append("Thrust to weight under 0.35. Takeoff will be long and climb weak.")
    if climb_ms <= 0 and thrust_n > 0:
        warnings.append("Climb rate is zero or negative at 1.3 x stall. It may lift off in ground effect and settle back.")
    elif climb_gradient_pct is not None and climb_gradient_pct < 5:
        warnings.append(f"Shallow climb gradient {climb_gradient_pct:.1f} percent. Obstacles at the end of the field are a real risk.")
    if bank_angle_deg >= 45:
        warnings.append(f"Bank {bank_angle_deg:.0f} degrees raises stall speed to {turn['turn_stall_kmh']:.1f} km/h at {turn['load_factor_g']:.2f} g. Fly at least {turn['turn_speed_kmh']:.1f} km/h in the turn to keep a 1.3 stall margin.")
    if glide_altitude_m > 0 and glide["glide_range_ground_m"] <= 0:
        warnings.append("Engine-out glide drifts backwards over the ground in this headwind. A landing spot ahead is out of reach on this heading.")
    if ceiling["service_ceiling_m"] is not None and \
            0 < ceiling["service_ceiling_m"] < 500:
        warnings.append(f"Low service ceiling about {ceiling['service_ceiling_m']} m in this model. Climb fades quickly with altitude, stay low and light.")
    if landing["landing_roll_m"] is None:
        warnings.append("Landing roll does not stop at this brake setting in this tailwind. Land into wind.")
    elif headwind < -2:
        warnings.append(f"Tailwind landing: touchdown ground speed {landing['touchdown_ground_kmh']:.1f} km/h and landing roll about {landing['landing_roll_m']:.1f} m. Turn around if you can.")
    if crosswind_est["crab_angle_deg"] is None:
        warnings.append(f"Crosswind {crosswind:.1f} m/s matches or beats approach speed. The model cannot hold the runway track.")
    elif crosswind_est["crab_angle_deg"] > 15:
        warnings.append(f"Crab angle {crosswind_est['crab_angle_deg']:.1f} degrees to hold the runway track, past the 15 degree rule of thumb. Max crosswind at 15 degrees is about {crosswind_est['max_crosswind_15deg_ms']:.1f} m/s at this weight.")
    if crosswind > 4:
        warnings.append(f"Crosswind {crosswind:.1f} m/s. Biplanes weathervane, use rudder on the roll.")
    if headwind < -2:
        warnings.append("Tailwind takeoff. Ground roll grows fast, turn around if you can.")
    gust_margin = stall_ms - gust_ms
    if gust_ms > 0.35 * stall_ms:
        warnings.append("Gusts are a large fraction of stall speed. Keep speed up on approach.")
    if abs(elevator_trim_deg) > 8:
        warnings.append("Large elevator trim usually means the CG is off. Fix balance, not trim.")
    return {
        "mass_kg": round(mass, 2), "payload_kg": round(payload_kg, 2),
        "weight_n": round(weight_n, 1), "thrust_n": round(thrust_n, 1),
        "thrust_to_weight": round(tw, 2),
        "wing_loading_n_m2": round(wing_loading, 1),
        "stall_kmh": round(stall_ms * 3.6, 1),
        "liftoff_kmh": round(liftoff_ms * 3.6, 1),
        "takeoff_roll_m": None if roll_m is None else round(roll_m, 1),
        "climb_ms": round(climb_ms, 2),
        "climb_ground_speed_ms": round(climb_ground_ms, 1),
        "climb_gradient_pct": climb_gradient_pct,
        "climb_angle_deg": climb_angle_deg,
        "distance_to_clear_15m_m": clear_15m_m,
        "climb_gradient_verdict": climb_gradient_verdict,
        "glide_altitude_m": glide_altitude_m,
        "best_glide_kmh": glide["best_glide_kmh"],
        "max_glide_ratio": glide["max_glide_ratio"],
        "glide_sink_ms": glide["glide_sink_ms"],
        "glide_time_s": glide["glide_time_s"],
        "glide_range_still_air_m": glide["glide_range_still_air_m"],
        "glide_range_ground_m": glide["glide_range_ground_m"],
        "glide_verdict": glide["glide_verdict"],
        "bank_angle_deg": turn["bank_angle_deg"],
        "load_factor_g": turn["load_factor_g"],
        "turn_stall_kmh": turn["turn_stall_kmh"],
        "turn_speed_kmh": turn["turn_speed_kmh"],
        "turn_radius_m": turn["turn_radius_m"],
        "turn_rate_deg_s": turn["turn_rate_deg_s"],
        "turn_time_180_s": turn["turn_time_180_s"],
        "turn_verdict": turn["turn_verdict"],
        "landing_brake_mu": landing_brake_mu,
        "approach_kmh": landing["approach_kmh"],
        "touchdown_kmh": landing["touchdown_kmh"],
        "touchdown_ground_kmh": landing["touchdown_ground_kmh"],
        "landing_air_distance_m": landing["landing_air_distance_m"],
        "landing_roll_m": landing["landing_roll_m"],
        "landing_total_m": landing["landing_total_m"],
        "landing_verdict": landing["landing_verdict"],
        "service_ceiling_m": ceiling["service_ceiling_m"],
        "absolute_ceiling_m": ceiling["absolute_ceiling_m"],
        "ceiling_model_cap_m": ceiling["ceiling_model_cap_m"],
        "climb_at_ceiling_cap_ms": ceiling["climb_at_ceiling_cap_ms"],
        "ceiling_verdict": ceiling["ceiling_verdict"],
        "crab_angle_deg": crosswind_est["crab_angle_deg"],
        "crab_approach_kmh": crosswind_est["crab_approach_kmh"],
        "track_ground_speed_kmh": crosswind_est["track_ground_speed_kmh"],
        "max_crosswind_15deg_ms": crosswind_est["max_crosswind_15deg_ms"],
        "crosswind_verdict": crosswind_est["crosswind_verdict"],
        "headwind_ms": round(headwind, 1), "crosswind_ms": round(crosswind, 1),
        "cg_shift_cm": round(cg_shift_cm, 2), "stability": stability,
        "gust_margin_ms": round(gust_margin, 1),
        "warnings": warnings,
    }
