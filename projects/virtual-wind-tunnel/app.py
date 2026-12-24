"""Virtual Wind Tunnel: educational airflow visualizer and force estimator.
Not CFD. Uses standard drag coefficients and thin airfoil theory for estimates.
"""
import csv, io, math
from flask import Flask, request, jsonify, Response

app = Flask(__name__)
VERSION = "2026-12-23 boundary layer estimate"

def speed_of_sound_ms(altitude_m):
    """ISA temperature lapse rate approximation: temperature falls about
    6.5 K per km up to 11 km, then stays near 216.7 K. Speed of sound is
    sqrt(gamma R T), so colder air at altitude means a lower sound speed
    and a higher Mach number at the same true airspeed."""
    temp_k = max(216.65, 288.15 - 0.0065 * max(0.0, altitude_m))
    return math.sqrt(1.4 * 287.05 * temp_k)
SHAPES = {
    "airfoil": {"name": "Airfoil wing", "cd0": 0.012, "area": 0.60, "length": 1.0},
    "sphere": {"name": "Sphere / ball", "cd0": 0.47, "area": 0.20, "length": 0.5},
    "cylinder": {"name": "Cylinder", "cd0": 1.10, "area": 0.30, "length": 0.5},
    "box": {"name": "Box / brick", "cd0": 1.05, "area": 0.35, "length": 0.6},
    "car": {"name": "Car", "cd0": 0.30, "area": 2.20, "length": 4.5},
    "jet": {"name": "F/A-18 style jet", "cd0": 0.025, "area": 37.0, "length": 17.0},
}

def reynolds_regime(reynolds, shape):
    """Name the flow regime the Reynolds number puts this run in.

    Reynolds number compares inertia to viscosity. Below about 100,000
    the boundary layer is mostly laminar and separates easily. Around
    200,000 to 400,000 a smooth sphere or cylinder hits the drag crisis,
    where drag drops sharply as the boundary layer turns turbulent, so
    a single fixed coefficient is least trustworthy right there.
    """
    if reynolds < 100000:
        return "laminar boundary layer, separation comes easily"
    if reynolds < 500000:
        if shape in ("sphere", "cylinder"):
            return "drag crisis range for round shapes, fixed coefficient is shaky here"
        return "transitional, boundary layer turning turbulent"
    return "turbulent boundary layer, coefficients are steadier here"

# Stall angles used by the lift model below, in one place so the margin
# readout can never disagree with the coefficients. Shapes not listed
# make no lift in this model, so they have no stall margin to report.
STALL_ANGLES = {"airfoil": 15.0, "jet": 18.0}

def stall_margin(shape, angle):
    """Degrees remaining before stall at the current angle of attack.

    Stall is symmetric in this model, so margin uses the absolute angle.
    A positive margin is room left to pull. Near zero the wing is about
    to stall, and a negative margin means it already has, by that many
    degrees. Pilots watch this gap because lift stops growing and drag
    climbs fast once it closes.
    """
    stall_angle = STALL_ANGLES.get(shape)
    if stall_angle is None:
        return {"stall_angle_deg": None, "stall_margin_deg": None,
                "stall_verdict": "no stall margin, this shape makes no lift in this model"}
    margin = round(stall_angle - abs(angle), 1)
    if margin < 0:
        verdict = f"stalled, {abs(margin)} degrees past the stall angle, lift falling and drag rising"
    elif margin <= 2:
        verdict = "near stall, ease the nose down before lift breaks"
    elif margin <= 5:
        verdict = "approaching stall, margin getting thin"
    else:
        verdict = "comfortable stall margin"
    return {"stall_angle_deg": stall_angle, "stall_margin_deg": margin,
            "stall_verdict": verdict}

# Induced drag factor k in cd = cd0 + k * cl^2, in one place so the
# induced drag readout can never disagree with the coefficients in
# simulate. Shapes not listed have no induced term in this model.
INDUCED_K = {"airfoil": 0.045, "jet": 0.08}

def induced_drag(shape, cl, cd, dynamic_pressure_pa, area_m2):
    """Split out the induced drag, the price of making lift.

    A wing makes lift by deflecting air downward, and the reaction
    tilts the lift vector backward. That backward part is induced
    drag, and it grows with lift coefficient squared, so it dominates
    at high angle of attack and low speed, exactly where a pilot
    feels the controls go mushy. Profile drag is the rest: skin
    friction, form drag, and past stall the separation term, which
    is why the share can fall again once stalled even though total
    drag is much worse. Shapes with no induced term in this model
    report None instead of a fake zero share.
    """
    k = INDUCED_K.get(shape)
    if k is None:
        return {"induced_drag_coefficient": None, "induced_drag_n": None,
                "induced_drag_share_pct": None,
                "induced_drag_verdict": "no induced drag readout, this shape makes no lift in this model"}
    induced_cd = k * cl * cl
    share = round(100 * induced_cd / cd, 1) if cd > 0 else None
    if share is None:
        verdict = "no drag to split at these settings"
    elif share >= 50:
        verdict = "induced drag dominates, lift is expensive at this angle"
    elif share >= 25:
        verdict = "induced drag is a large share, easing the angle cuts it fast"
    else:
        verdict = "profile drag dominates, induced drag is a small share here"
    return {"induced_drag_coefficient": round(induced_cd, 4),
            "induced_drag_n": round(dynamic_pressure_pa * area_m2 * induced_cd, 1),
            "induced_drag_share_pct": share,
            "induced_drag_verdict": verdict}

def drag_power(drag_n, speed_ms):
    """Power needed just to overcome drag, P = drag times speed.

    This is the thrust power that must reach the air. A real engine
    needs more, because propellers and jets are not perfectly
    efficient, and climbing or accelerating costs extra on top. Drag
    grows with speed squared, so drag power grows with speed cubed.
    Double the speed and holding it takes about eight times the power,
    which is why top speed is so expensive.
    """
    if not (math.isfinite(drag_n) and math.isfinite(speed_ms)) or drag_n < 0 or speed_ms < 0:
        raise ValueError("Drag and speed must be finite and at or above zero.")
    watts = drag_n * speed_ms
    return {"drag_power_w": round(watts, 1),
            "drag_power_kw": round(watts / 1000, 2),
            # Mechanical horsepower, 1 hp = 745.7 watts.
            "drag_power_hp": round(watts / 745.7, 2)}

def glide_performance(shape, cl, cd, speed_ms):
    """Sink rate and glide range if the engine quit at these settings.

    In a steady unpowered glide the flight path tilts down at an angle
    whose tangent is drag over lift, cd over cl, so the sink rate is
    speed times sin of that angle, which works out to speed times cd
    divided by sqrt(cl squared plus cd squared). Glide range from a
    given height is that height times cl over cd, which is why pilots
    care about lift to drag ratio: it is literally how many metres
    forward each metre of altitude buys. This assumes a steady glide
    at the current angle and speed with no wind, so it is an
    educational estimate, not a flight manual number. Shapes that
    make no lift, and lifting shapes at zero or negative lift, report
    None instead of a fake glide.
    """
    if not (math.isfinite(cl) and math.isfinite(cd) and math.isfinite(speed_ms)) or speed_ms < 0:
        raise ValueError("Coefficients and speed must be finite, speed at or above zero.")
    empty = {"glide_ratio": None, "sink_rate_ms": None, "sink_rate_fpm": None,
             "glide_range_km_from_1000m": None}
    if shape not in STALL_ANGLES:
        return {**empty,
                "glide_verdict": "no glide readout, this shape makes no lift in this model"}
    if cl <= 0 or cd <= 0:
        return {**empty,
                "glide_verdict": "no glide at this angle, lift is zero or negative, raise the nose to glide"}
    sink = speed_ms * cd / math.sqrt(cl * cl + cd * cd)
    if sink < 1:
        verdict = "sailplane like sink, altitude lasts a long time"
    elif sink < 2.5:
        verdict = "typical small airplane glide, a few minutes per thousand metres"
    elif sink < 5:
        verdict = "steep glide, altitude goes quickly"
    else:
        verdict = "very steep and fast glide, jet like, altitude goes in well under a minute per thousand metres"
    return {"glide_ratio": round(cl / cd, 2),
            "sink_rate_ms": round(sink, 2),
            # 1 m/s is 196.85 feet per minute, the unit variometers use.
            "sink_rate_fpm": round(sink * 196.85),
            "glide_range_km_from_1000m": round(cl / cd, 1),
            "glide_verdict": verdict}

def turn_performance(shape, angle, speed_ms):
    """Banked turn radius, rate, and accelerated stall margin.

    In a coordinated level turn the lift vector tilts with the bank,
    so total lift must grow by the load factor 1 over cos(bank) just
    to keep the vertical part equal to weight. That is why stall
    speed rises by sqrt(load factor) in a turn, and why a wing can
    stall at a speed that was safe wings level: an accelerated stall.
    This readout assumes the current angle is holding level flight
    wings level, so at 30 and 45 degrees of bank the wing needs that
    load factor times the lift coefficient. Before stall lift
    coefficient is roughly proportional to angle in this model, so
    the required angle scales by the load factor too, and the margin
    left to the stall angle shrinks. Turn radius is speed squared
    over g tan(bank) and turn rate is g tan(bank) over speed, so
    faster turns are much wider. Shapes that make no lift, and
    lifting shapes at zero or negative angle, report None instead
    of a fake turn.
    """
    if not (math.isfinite(angle) and math.isfinite(speed_ms)) or speed_ms < 0:
        raise ValueError("Angle and speed must be finite, speed at or above zero.")
    empty = {}
    for bank in (30, 45):
        empty[f"turn_{bank}_load_factor"] = None
        empty[f"turn_{bank}_radius_m"] = None
        empty[f"turn_{bank}_rate_deg_s"] = None
        empty[f"turn_{bank}_stall_speed_multiplier"] = None
        empty[f"turn_{bank}_required_angle_deg"] = None
        empty[f"turn_{bank}_stall_margin_deg"] = None
    if shape not in STALL_ANGLES:
        return {**empty,
                "turn_verdict": "no turn readout, this shape makes no lift in this model"}
    if angle <= 0:
        return {**empty,
                "turn_verdict": "no turn readout at this angle, lift is zero or negative, raise the nose first"}
    out = {}
    for bank in (30, 45):
        load = 1.0 / math.cos(math.radians(bank))
        required_angle = angle * load
        out[f"turn_{bank}_load_factor"] = round(load, 2)
        out[f"turn_{bank}_radius_m"] = round(
            speed_ms * speed_ms / (9.81 * math.tan(math.radians(bank))))
        out[f"turn_{bank}_rate_deg_s"] = round(math.degrees(
            9.81 * math.tan(math.radians(bank)) / speed_ms), 1) if speed_ms > 0 else None
        out[f"turn_{bank}_stall_speed_multiplier"] = round(math.sqrt(load), 2)
        out[f"turn_{bank}_required_angle_deg"] = round(required_angle, 1)
        out[f"turn_{bank}_stall_margin_deg"] = round(
            STALL_ANGLES[shape] - required_angle, 1)
    margin45 = out["turn_45_stall_margin_deg"]
    if angle > STALL_ANGLES[shape]:
        verdict = "already stalled wings level, banking only makes it worse"
    elif margin45 < 0:
        verdict = ("accelerated stall at 45 degrees of bank, the turn needs "
                   "more angle than the wing has, ease the bank or lower the nose")
    elif margin45 <= 2:
        verdict = "near accelerated stall at 45 degrees of bank, margin is thin in a steep turn"
    elif out["turn_30_stall_margin_deg"] <= 2:
        verdict = "near accelerated stall even at 30 degrees of bank"
    else:
        verdict = "comfortable turn margin at 30 and 45 degrees of bank at this angle"
    out["turn_verdict"] = verdict
    return out

# Lift curve slope dCl/dalpha for each shape in this model, per
# degree, before and past stall, in one place so the readout can
# never disagree with the coefficients in simulate. The airfoil is
# thin airfoil theory, 2 pi per radian. The jet slope is lower, as
# a finite low aspect ratio wing loses slope to tip effects. Past
# stall the slope goes negative, which is the whole danger: pulling
# more angle makes less lift. The car makes downforce that grows
# with angle, so its slope is negative by design. Shapes not listed
# make no lift and report None instead of a fake zero slope.
LIFT_SLOPES_PER_DEG = {
    "airfoil": (2 * math.pi / 57.29577951308232, -0.06),
    "jet": (0.08, -0.05),
    "car": (-0.02, -0.02),
}

def lift_curve_slope(shape, angle):
    """How fast lift coefficient grows with angle, and its sign.

    This slope is why a wing feels responsive in the linear range:
    each extra degree buys the same extra lift, so controls and
    gusts answer predictably. At stall the slope flips negative and
    the same pull that used to climb now sinks, which no amount of
    elevator fixes until the nose drops. The readout gives the
    slope per degree and per radian (the unit textbooks use, where
    thin airfoil theory says 2 pi, about 6.28), the regime, and the
    lift coefficient change the next degree would buy at the
    current slope, which near the stall angle is an approximation
    because the slope itself is about to flip.
    """
    if not math.isfinite(angle):
        raise ValueError("Angle must be finite.")
    slopes = LIFT_SLOPES_PER_DEG.get(shape)
    if slopes is None:
        return {"lift_curve_slope_per_deg": None,
                "lift_curve_slope_per_rad": None,
                "cl_change_next_degree": None,
                "lift_slope_regime": "no lift curve",
                "lift_slope_verdict": "no lift curve slope, this shape makes no lift in this model"}
    stall_angle = STALL_ANGLES.get(shape)
    stalled = stall_angle is not None and abs(angle) > stall_angle
    slope_deg = slopes[1] if stalled else slopes[0]
    if shape == "car":
        regime = "downforce slope"
        verdict = ("negative slope by design, more angle makes more "
                   "downforce, which is what a car wants for grip")
    elif stalled:
        regime = "stalled, slope negative"
        verdict = ("slope is negative past stall, pulling more angle "
                   "makes less lift, lower the nose to recover")
    elif shape == "airfoil":
        regime = "linear lift range"
        verdict = ("thin airfoil slope, 2 pi per radian, each degree "
                   "buys the same lift until stall flips the slope")
    else:
        regime = "linear lift range"
        verdict = ("finite wing slope below the thin airfoil 2 pi, "
                   "tip effects cost lift per degree, until stall "
                   "flips the slope")
    return {"lift_curve_slope_per_deg": round(slope_deg, 4),
            "lift_curve_slope_per_rad": round(slope_deg * 57.29577951308232, 2),
            "cl_change_next_degree": round(slope_deg, 4),
            "lift_slope_regime": regime,
            "lift_slope_verdict": verdict}

# Maximum lift coefficient in this model, reached at the stall
# angle, in one place so the stall speed margin readout can never
# disagree with simulate. Airfoil: thin airfoil 2 pi times 15
# degrees in radians. Jet: 0.08 per degree times 18 degrees.
CL_MAX = {"airfoil": 2 * math.pi * math.radians(15.0), "jet": 0.08 * 18.0}

def stall_speed_margin(shape, angle, cl):
    """How far above stall speed this angle is, as a ratio.

    Stall margin in degrees says how much angle is left. Pilots
    also think in speed: at a fixed weight, lift equals weight at
    stall when cl reaches cl max, and at any lower cl the same
    weight needs speed higher by sqrt(cl max over cl). So a wing
    using 40 percent of its maximum lift coefficient is flying at
    about 1.58 times stall speed, and the classic 1.3 approach
    margin corresponds to using about 59 percent of cl max. That
    is the number that says whether slowing down a little is fine
    or fatal. It assumes the current lift equals weight, so read
    it as a coefficient margin when the tunnel lift is not holding
    anything up. Past stall cl falls, which would fake a bigger
    margin, so a stalled wing reports no ratio instead. Shapes
    that make no lift, and zero or negative cl, report None.
    """
    if not (math.isfinite(angle) and math.isfinite(cl)):
        raise ValueError("Angle and cl must be finite.")
    cl_max = CL_MAX.get(shape)
    empty = {"cl_max": None, "cl_used_pct_of_max": None,
             "speed_ratio_vs_stall": None, "speed_margin_pct": None}
    if cl_max is None:
        return {**empty,
                "stall_speed_verdict": "no stall speed margin, this shape makes no lift in this model"}
    if abs(angle) > STALL_ANGLES[shape]:
        return {**empty, "cl_max": round(cl_max, 2),
                "stall_speed_verdict": "stalled, cl is falling so a speed margin ratio would be fake, lower the nose first"}
    if cl <= 0:
        return {**empty, "cl_max": round(cl_max, 2),
                "stall_speed_verdict": "no stall speed margin at zero or negative lift, raise the nose first"}
    ratio = math.sqrt(cl_max / cl)
    if ratio < 1.1:
        verdict = "dangerously close to stall speed, almost no speed margin"
    elif ratio < 1.3:
        verdict = "thin speed margin, below the usual 1.3 approach margin"
    elif ratio < 1.6:
        verdict = "comfortable speed margin, around approach speed territory"
    else:
        verdict = "large speed margin, cruise like, lift coefficient well below maximum"
    return {"cl_max": round(cl_max, 2),
            "cl_used_pct_of_max": round(100 * cl / cl_max, 1),
            "speed_ratio_vs_stall": round(ratio, 2),
            "speed_margin_pct": round(100 * (ratio - 1), 1),
            "stall_speed_verdict": verdict}


def equivalent_flat_plate(drag_n, dynamic_pressure_pa):
    """Equivalent flat plate area, drag divided by dynamic pressure.

    Drag coefficients hide the size of the thing. A jet and a model
    wing can share a cd while their drag differs by orders of
    magnitude, because cd is measured against very different
    reference areas. Equivalent flat plate area f = drag / q, which
    is cd times reference area, puts it back in plain area units:
    the drag equals a flat plate of area f, drag coefficient 1.0,
    held square to the wind. That is why designers quote it when
    comparing whole airplanes, cars and buildings. It does not
    depend on speed or altitude in this model, only on cd and
    reference area, so doubling speed quadruples drag while f stays
    put, which is the check that the readout is honest. The square
    side is the side of a square with the same area, for a size
    you can picture. Zero dynamic pressure reports None instead of
    dividing by zero.
    """
    if not (math.isfinite(drag_n) and math.isfinite(dynamic_pressure_pa)) \
            or drag_n < 0 or dynamic_pressure_pa < 0:
        raise ValueError("Drag and dynamic pressure must be finite and at or above zero.")
    if dynamic_pressure_pa == 0:
        return {"flat_plate_area_m2": None, "flat_plate_area_cm2": None,
                "flat_plate_area_ft2": None, "flat_plate_square_side_cm": None,
                "flat_plate_verdict": "no flat plate area at zero dynamic pressure"}
    area_m2 = drag_n / dynamic_pressure_pa
    if area_m2 < 0.02:
        verdict = "very slippery, drag like a small plate held square to the wind"
    elif area_m2 < 0.1:
        verdict = "slippery, drag like a modest plate held square to the wind"
    elif area_m2 < 0.5:
        verdict = "draggy, drag like a large plate held square to the wind"
    else:
        verdict = "very draggy or very large, drag like a barn door held square to the wind"
    return {"flat_plate_area_m2": round(area_m2, 4),
            "flat_plate_area_cm2": round(area_m2 * 10000),
            "flat_plate_area_ft2": round(area_m2 * 10.7639, 3),
            "flat_plate_square_side_cm": round(math.sqrt(area_m2) * 100, 1),
            "flat_plate_verdict": verdict}


# Pitching moment coefficient about the aerodynamic center, assumed
# for this readout. A cambered airfoil carries a nose down moment
# even at zero lift, about minus 0.10 for a typical cambered
# section. The jet value is smaller, as a whole airplane moment
# depends on the tail and fuselage too, so treat both as stated
# educational assumptions, not measured data for these shapes. A
# symmetric section would be near zero and its center of pressure
# would sit fixed at the quarter chord.
CM_AC = {"airfoil": -0.10, "jet": -0.05}

def center_of_pressure(shape, angle, cl):
    """Where the lift effectively acts, as percent of chord.

    Lift is spread along the chord, but for balance and trim it
    acts as if concentrated at the center of pressure. With the
    aerodynamic center at the quarter chord, 25 percent, thin
    airfoil theory gives x_cp over c = 0.25 minus cm_ac over cl.
    Because camber adds a constant nose down moment, the center
    of pressure sits well aft at low lift and walks forward
    toward the quarter chord as angle and cl rise. That travel is
    why trim and stability change with speed, and why designers
    usually quote moment about the aerodynamic center instead,
    which stays put. At very low cl the formula puts the center
    of pressure behind the trailing edge, which is the math
    saying the pitching moment dominates the small lift, not a
    point on the wing you can touch. Past stall separation moves
    the real center of pressure unpredictably, so no estimate is
    reported there. Shapes that make no lift, and zero or
    negative cl, report None instead of a fake point.
    """
    if not (math.isfinite(angle) and math.isfinite(cl)):
        raise ValueError("Angle and cl must be finite.")
    cm_ac = CM_AC.get(shape)
    empty = {"center_of_pressure_pct_chord": None,
             "aerodynamic_center_pct_chord": None,
             "pitching_moment_coefficient_ac": None,
             "cp_aft_of_ac_pct_chord": None}
    if cm_ac is None:
        return {**empty,
                "center_of_pressure_verdict": "no center of pressure, this shape makes no lift in this model"}
    base = {**empty, "aerodynamic_center_pct_chord": 25.0,
            "pitching_moment_coefficient_ac": cm_ac}
    if abs(angle) > STALL_ANGLES[shape]:
        return {**base,
                "center_of_pressure_verdict": "stalled, separation moves the center of pressure unpredictably, so no estimate is reported"}
    if cl <= 0:
        return {**base,
                "center_of_pressure_verdict": "no center of pressure at zero or negative lift, raise the nose first"}
    cp_pct = 100 * (0.25 - cm_ac / cl)
    if cp_pct > 100:
        verdict = "behind the trailing edge, lift is so small the camber pitching moment dominates"
    elif cp_pct > 60:
        verdict = "far aft on the chord, low lift, it walks forward as angle rises"
    elif cp_pct > 40:
        verdict = "aft of the quarter chord aerodynamic center, typical cruise territory for a cambered wing"
    else:
        verdict = "close to the quarter chord aerodynamic center, high lift pulls it forward"
    return {"center_of_pressure_pct_chord": round(cp_pct, 1),
            "aerodynamic_center_pct_chord": 25.0,
            "pitching_moment_coefficient_ac": cm_ac,
            "cp_aft_of_ac_pct_chord": round(cp_pct - 25.0, 1),
            "center_of_pressure_verdict": verdict}

# Standard vertical gust used for the gust response readout, in
# metres per second. Five metres per second is a strong thermal
# or rotor gust, stated here so the readout is checkable, not a
# claim about the weather outside.
GUST_SPEED_MS = 5.0

def gust_response(shape, angle, speed_ms, dynamic_pressure_pa, area_m2, cl):
    """What a sudden upward gust does to angle, lift, and stall margin.

    A vertical gust tilts the relative wind, so the wing sees an
    instant angle increase of atan(gust speed over flight speed)
    before the airplane can pitch or climb away. That is why the
    same gust is violent at low speed and mild at high speed in
    angle terms: 5 m/s at 180 km/h adds about 5.7 degrees, at
    360 km/h only about 2.9. Lift jumps by the lift curve slope
    times that angle, times dynamic pressure and area, so the
    force jump still grows with speed even as the angle jump
    shrinks. The dangerous case is slow flight near stall, where
    one gust can push the angle past the stall angle with no
    pilot input at all, which is why approach speed carries a
    gust margin. Past stall the slope is negative in this model,
    so the gust adds angle but not lift. Shapes that make no
    lift, including the car with its downforce slope, report
    None instead of a fake gust load. Educational estimate: the
    gust is assumed to hit the whole wing at once with no
    alleviation from the wing moving with the air.
    """
    for value in (angle, speed_ms, dynamic_pressure_pa, area_m2, cl):
        if not math.isfinite(value):
            raise ValueError("Gust inputs must be finite.")
    if speed_ms <= 0:
        raise ValueError("Speed must be above zero for a gust angle.")
    if dynamic_pressure_pa < 0 or area_m2 < 0:
        raise ValueError("Dynamic pressure and area must be at or above zero.")
    empty = {"gust_speed_ms": GUST_SPEED_MS, "gust_delta_angle_deg": None,
             "gust_delta_cl": None, "gust_delta_lift_n": None,
             "gust_delta_lift_pct": None, "gust_angle_after_deg": None,
             "gust_stall_margin_after_deg": None}
    if shape not in STALL_ANGLES:
        return {**empty,
                "gust_verdict": "no gust readout, this shape makes no lift in this model"}
    delta_angle = math.degrees(math.atan(GUST_SPEED_MS / speed_ms))
    slopes = LIFT_SLOPES_PER_DEG[shape]
    slope = slopes[1] if angle > STALL_ANGLES[shape] else slopes[0]
    delta_cl = slope * delta_angle
    angle_after = angle + delta_angle
    margin_after = STALL_ANGLES[shape] - angle_after
    delta_pct = round(100 * delta_cl / cl, 1) if cl > 0 else None
    if angle > STALL_ANGLES[shape]:
        verdict = "already stalled, the gust adds angle but lift does not grow past stall"
    elif margin_after < 0:
        verdict = ("gust stalls the wing, the angle jump alone pushes "
                   "past the stall angle, carry more speed in gusty air")
    elif margin_after <= 2:
        verdict = "gust leaves almost no stall margin, slow and gusty is a bad mix"
    elif delta_pct is not None and delta_pct >= 50:
        verdict = ("big lift jump from one gust, expect a sharp balloon "
                   "upward at this speed")
    else:
        verdict = "moderate gust response, lift jumps but stall margin survives"
    return {"gust_speed_ms": GUST_SPEED_MS,
            "gust_delta_angle_deg": round(delta_angle, 2),
            "gust_delta_cl": round(delta_cl, 3),
            "gust_delta_lift_n": round(
                dynamic_pressure_pa * area_m2 * delta_cl, 1),
            "gust_delta_lift_pct": delta_pct,
            "gust_angle_after_deg": round(angle_after, 1),
            "gust_stall_margin_after_deg": round(margin_after, 1),
            "gust_verdict": verdict}

def compressibility_correction(shape, angle, mach, cl, lift_n):
    """Prandtl-Glauert correction to the incompressible lift.

    The coefficients in this model are incompressible, which is
    fine at model airplane speeds and quietly wrong as Mach
    climbs: air piles up and thins over the wing, so pressure
    differences, and lift at the same angle, grow by about
    1 over sqrt(1 minus Mach squared). That is the
    Prandtl-Glauert rule. At Mach 0.15 it adds about 1 percent,
    at Mach 0.41 about 9.5 percent, at Mach 0.65 about 32
    percent, so the same jet at the same angle makes notably
    more lift than the incompressible number claims, and more
    again at altitude where colder air raises Mach at the same
    true airspeed. The rule is subsonic only: past Mach 0.8
    shock waves form, drag rises sharply, and no correction
    factor rescues incompressible coefficients, so no corrected
    lift is reported there. Past stall separation breaks the
    attached flow the rule assumes, so no correction is
    reported there either. Shapes that make no lift, including
    the car with its downforce slope, report None instead of a
    fake correction. Educational estimate, lift only, the drag
    rise near Mach 1 is not modelled.
    """
    for value in (angle, mach, cl, lift_n):
        if not math.isfinite(value):
            raise ValueError("Compressibility inputs must be finite.")
    if mach < 0:
        raise ValueError("Mach must be at or above zero.")
    empty = {"compressibility_factor": None,
             "cl_compressibility_corrected": None,
             "lift_compressibility_corrected_n": None,
             "lift_compressibility_increase_pct": None}
    if shape not in STALL_ANGLES:
        return {**empty,
                "compressibility_verdict": "no compressibility readout, this shape makes no lift in this model"}
    if abs(angle) > STALL_ANGLES[shape]:
        return {**empty,
                "compressibility_verdict": "stalled, separated flow breaks the attached flow correction, so no corrected lift is reported"}
    if mach >= 0.8:
        return {**empty,
                "compressibility_verdict": "transonic, shock waves form and the Prandtl-Glauert rule no longer applies, so no corrected lift is reported"}
    factor = 1.0 / math.sqrt(1.0 - mach * mach)
    increase_pct = 100 * (factor - 1.0)
    if increase_pct < 2:
        verdict = "compressibility is negligible at this Mach, the incompressible lift is fine"
    elif increase_pct < 10:
        verdict = "compressibility is starting to matter, real lift runs a few percent above the incompressible number"
    elif increase_pct < 25:
        verdict = "compressibility matters, lift at this angle is well above the incompressible number"
    else:
        verdict = "strong compressibility effect, approaching the transonic range where this correction stops working"
    return {"compressibility_factor": round(factor, 3),
            "cl_compressibility_corrected": round(cl * factor, 3),
            "lift_compressibility_corrected_n": round(lift_n * factor, 1),
            "lift_compressibility_increase_pct": round(increase_pct, 1),
            "compressibility_verdict": verdict}

# Transition Reynolds number assumed for the boundary layer
# estimate, the standard flat plate value. Below it the layer is
# treated as laminar all the way to the rear, at or above it as
# turbulent. Real transition is gradual and moves with roughness,
# pressure gradient and free stream turbulence, so this is a
# stated assumption, not a measured property of these shapes.
TRANSITION_REYNOLDS = 500000

# How far to trust a flat plate boundary layer correlation on
# each shape. Streamlined shapes get a rough estimate. A car
# body separates at the rear. On bluff shapes separation, not
# skin friction, dominates drag, so the numbers are crude and
# order of magnitude only.
BOUNDARY_LAYER_QUALITY = {
    "airfoil": "rough flat plate estimate",
    "jet": "rough flat plate estimate",
    "car": "rough flat plate estimate, body shape and rear separation matter",
    "sphere": "crude flat plate estimate only, separation dominates drag on this bluff shape",
    "cylinder": "crude flat plate estimate only, separation dominates drag on this bluff shape",
    "box": "crude flat plate estimate only, separation dominates drag on this bluff shape",
}

def boundary_layer(shape, angle, reynolds, length_m):
    """Boundary layer thickness and skin friction at the rear.

    Air touching the surface is dragged to a stop, and the thin
    layer where it speeds back up to free stream is the boundary
    layer. Its thickness at the trailing edge or rear of the
    object sets how much slow air the wake inherits, and its
    state decides separation: a laminar layer is thin and low
    friction but separates easily, which is why low Reynolds
    wings stall early, while a turbulent layer is thicker and
    higher friction but clings on far better. This uses the
    textbook flat plate correlations with the characteristic
    length as the streamwise run length x and the Reynolds
    number already computed for the run. Laminar, below the
    assumed transition Reynolds number of 500,000: thickness
    about 5x over sqrt(Re) and average skin friction
    coefficient Cf about 1.328 over sqrt(Re). Turbulent, at or
    above transition: thickness about 0.37x over Re to the 0.2
    and Cf about 0.074 over Re to the 0.2. Cf here is the
    average over one side of a flat plate, not this model's
    drag coefficient, which uses a reference area and includes
    form and induced drag, so the two are not interchangeable.
    The simple switch at transition is abrupt, and the
    turbulent formulas assume turbulence from the front, so
    just past transition they likely overestimate both numbers
    because a real layer is laminar over its front part. Angle,
    roughness and pressure gradient are ignored. Past stall
    the flow over a lifting shape is separated, so no attached
    boundary layer estimate is reported there. Zero Reynolds
    number or zero length reports None instead of dividing by
    zero. Educational estimate, not CFD.
    """
    for value in (angle, reynolds, length_m):
        if not math.isfinite(value):
            raise ValueError("Boundary layer inputs must be finite.")
    if reynolds < 0 or length_m < 0:
        raise ValueError("Reynolds number and length must be at or above zero.")
    if shape not in SHAPES:
        raise ValueError(f"Unknown shape: {shape}")
    empty = {"boundary_layer_thickness_mm": None,
             "boundary_layer_pct_length": None,
             "skin_friction_coefficient": None,
             "boundary_layer_regime": None,
             "boundary_layer_transition_reynolds": TRANSITION_REYNOLDS,
             "boundary_layer_run_length_m": round(length_m, 3),
             "boundary_layer_estimate_quality": None}
    if reynolds == 0 or length_m == 0:
        return {**empty,
                "boundary_layer_verdict": "no boundary layer estimate at zero Reynolds number or zero length"}
    if shape in STALL_ANGLES and abs(angle) > STALL_ANGLES[shape]:
        return {**empty,
                "boundary_layer_verdict": "stalled, the flow is separated so no attached boundary layer estimate is reported"}
    if reynolds < TRANSITION_REYNOLDS:
        regime = "laminar"
        thickness_m = 5.0 * length_m / math.sqrt(reynolds)
        cf = 1.328 / math.sqrt(reynolds)
        verdict = ("laminar boundary layer, thin and low friction but it "
                   "separates easily, which is why low Reynolds wings "
                   "stall early")
    else:
        regime = "turbulent"
        thickness_m = 0.37 * length_m / reynolds ** 0.2
        cf = 0.074 / reynolds ** 0.2
        if reynolds < 2000000:
            verdict = ("just past the assumed transition, the turbulent "
                       "correlation assumes turbulence from the front and "
                       "likely overestimates thickness and skin friction, "
                       "real transition is gradual")
        elif 100 * thickness_m / length_m < 1:
            verdict = ("thin turbulent boundary layer relative to length "
                       "at this high Reynolds number, it resists "
                       "separation but skin friction adds up over the "
                       "whole surface")
        else:
            verdict = ("turbulent boundary layer a few percent of the "
                       "length thick at the rear, thicker and higher "
                       "friction than laminar but far more resistant "
                       "to separation")
    return {"boundary_layer_thickness_mm": round(thickness_m * 1000, 1),
            "boundary_layer_pct_length": round(
                100 * thickness_m / length_m, 2),
            "skin_friction_coefficient": round(cf, 5),
            "boundary_layer_regime": regime,
            "boundary_layer_transition_reynolds": TRANSITION_REYNOLDS,
            "boundary_layer_run_length_m": round(length_m, 3),
            "boundary_layer_estimate_quality":
                BOUNDARY_LAYER_QUALITY[shape],
            "boundary_layer_verdict": verdict}

def simulate(shape="airfoil", speed_kmh=120, angle=6, scale=1.0, altitude_m=0):
    if shape not in SHAPES: raise ValueError(f'Unknown shape: {shape}')
    cfg = SHAPES[shape]
    # Reject nan and infinity instead of letting them slip through the clamps
    # below and produce nan forces.
    for name, value in (("speed_kmh", speed_kmh), ("angle", angle),
                        ("scale", scale), ("altitude_m", altitude_m)):
        if not math.isfinite(float(value)):
            raise ValueError(f"{name} must be a finite number.")
    speed = max(1.0, min(1200.0, float(speed_kmh))) / 3.6
    angle = max(-20.0, min(30.0, float(angle)))
    scale = max(0.2, min(3.0, float(scale)))
    altitude_m = max(0.0, min(12000.0, float(altitude_m)))
    rho = 1.225 * math.exp(-altitude_m / 8500.0)
    area = cfg["area"] * scale * scale
    length = cfg["length"] * scale
    q = 0.5 * rho * speed * speed
    alpha = math.radians(angle)
    if shape == "airfoil":
        # Stall is symmetric: past 15 degrees either way, lift falls.
        cl = 2 * math.pi * alpha if abs(angle) <= 15 else math.copysign(max(0.2, 1.65 - 0.06 * (abs(angle) - 15)), angle)
        cd = cfg["cd0"] + INDUCED_K["airfoil"] * cl * cl + (0.02 * max(0, abs(angle) - 15) ** 1.5)
    elif shape == "jet":
        cl = 0.08 * angle if abs(angle) <= 18 else math.copysign(max(0.3, 1.44 - 0.05 * (abs(angle) - 18)), angle)
        cd = cfg["cd0"] + INDUCED_K["jet"] * cl * cl + 0.012 * max(0, abs(angle) - 18) ** 1.5
    elif shape == "car":
        cl = -0.02 * angle
        cd = cfg["cd0"] * (1 + 0.01 * abs(angle))
    elif shape == "sphere":
        cl = 0.0
        cd = cfg["cd0"]  # a sphere looks the same from every angle
    else:
        cl = 0.0
        cd = cfg["cd0"] * (1 + 0.005 * abs(angle))
    drag = q * area * cd
    lift = q * area * cl
    reynolds = rho * speed * length / 1.81e-5
    sound = speed_of_sound_ms(altitude_m)
    mach = speed / sound
    # The coefficients here are incompressible estimates. Near Mach 1 real
    # drag rises sharply from shock waves, which this model does not capture,
    # so flag the regime instead of presenting the number as exact.
    flow_regime = ("transonic, coefficients unreliable" if mach >= 0.8
                   else "high subsonic, compressibility starting" if mach >= 0.6
                   else "subsonic")
    return {
        "shape": shape, "name": cfg["name"], "speed_kmh": round(speed * 3.6, 1),
        "speed_ms": round(speed, 2), "angle_deg": angle, "scale": scale,
        "altitude_m": altitude_m, "air_density": round(rho, 3),
        "dynamic_pressure_pa": round(q, 1), "reference_area_m2": round(area, 3),
        "cd": round(cd, 4), "cl": round(cl, 3),
        "drag_n": round(drag, 1), "lift_n": round(lift, 1),
        "drag_kgf": round(drag / 9.81, 1), "lift_kgf": round(lift / 9.81, 1),
        "reynolds": int(reynolds),
        "reynolds_regime": reynolds_regime(reynolds, shape),
        "mach": round(mach, 3), "speed_of_sound_ms": round(sound, 1),
        "flow_regime": flow_regime,
        # Lift to drag ratio is the efficiency number pilots and designers
        # compare. Shapes with no lift report 0 rather than dividing by drag
        # and implying they glide.
        "lift_drag_ratio": round(cl / cd, 2) if cd > 0 and cl != 0 else 0,
        "stall_warning": bool(shape in STALL_ANGLES and abs(angle) > STALL_ANGLES[shape]),
        **drag_power(drag, speed),
        **induced_drag(shape, cl, cd, q, area),
        **stall_margin(shape, angle),
        **glide_performance(shape, cl, cd, speed),
        **turn_performance(shape, angle, speed),
        **lift_curve_slope(shape, angle),
        **stall_speed_margin(shape, angle, cl),
        **equivalent_flat_plate(drag, q),
        **center_of_pressure(shape, angle, cl),
        **gust_response(shape, angle, speed, q, area, cl),
        **compressibility_correction(shape, angle, mach, cl, lift),
        **boundary_layer(shape, angle, reynolds, length),
        "note": "Educational estimate using standard coefficients, not CFD. Drag power required is drag times speed, the thrust power that must reach the air before engine and propeller losses. Induced drag is the k times cl squared part of the drag coefficient, the price of making lift. Glide sink rate and range assume a steady unpowered glide at the current angle and speed with no wind. Turn radius, rate, and accelerated stall margin assume a coordinated level turn holding altitude at the current angle and speed. Lift curve slope is dCl per degree and per radian in this model, positive in the linear range and negative past stall. Stall speed margin is sqrt(cl max over cl), the speed ratio above stall at the same weight if current lift equals weight, and it is not reported past stall where cl falls. Equivalent flat plate area is drag divided by dynamic pressure, cd times reference area, the area of a plate with drag coefficient 1.0 held square to the wind that would make the same drag, so it compares whole shapes where cd alone hides size. Center of pressure is 0.25 minus cm_ac over cl as percent of chord, with assumed camber pitching moment coefficients of minus 0.10 for the airfoil and minus 0.05 for the jet about the quarter chord aerodynamic center, so it walks forward as lift rises and is not reported past stall. Gust response assumes a sudden 5 m/s upward gust hitting the whole wing at once, adding atan(gust over speed) degrees of angle and slope times that angle of lift coefficient, so slow flight near stall can be gust stalled with no pilot input. Compressibility correction is the Prandtl-Glauert factor 1 over sqrt(1 minus Mach squared) applied to lift only, negligible at low Mach and about 32 percent at Mach 0.65, and it is not reported past stall or at Mach 0.8 and above where shock waves break the rule. Boundary layer thickness and skin friction coefficient are flat plate correlations using the characteristic length as run length, laminar 5x over sqrt(Re) and Cf 1.328 over sqrt(Re) below the assumed transition Reynolds number of 500,000, turbulent 0.37x over Re to the 0.2 and Cf 0.074 over Re to the 0.2 at or above it, with Cf averaged over one side of a plate and not interchangeable with the drag coefficient. The switch at transition is abrupt and the turbulent formulas likely overestimate just past it, bluff shapes get a crude order of magnitude estimate only because separation dominates their drag, and no attached estimate is reported past stall.",
    }

def best_angle(shape="airfoil", speed_kmh=180, scale=1.0, altitude_m=0):
    """Sweep angle of attack and find where lift to drag ratio peaks.

    That angle is the best glide angle: most lift for the least drag.
    For a thin airfoil it sits near 5 degrees, well before stall, because
    induced drag grows with lift squared while profile drag stays fixed.
    Shapes that make no lift have no best glide angle and report None
    instead of a fake optimum.
    """
    if shape not in SHAPES: raise ValueError(f'Unknown shape: {shape}')
    best=None
    angle=0.0
    while angle<=20.0:
        r=simulate(shape,speed_kmh,angle,scale,altitude_m)
        if r["lift_drag_ratio"]>0 and (best is None or r["lift_drag_ratio"]>best["lift_drag_ratio"]):
            best={"shape":shape,"angle_deg":round(angle,1),
                  "lift_drag_ratio":r["lift_drag_ratio"],
                  "cl":r["cl"],"cd":r["cd"],
                  "lift_n":r["lift_n"],"drag_n":r["drag_n"],
                  "stall_warning":r["stall_warning"]}
        angle+=0.5
    if best is None:
        return {"shape":shape,"angle_deg":None,"lift_drag_ratio":0,
                "note":"This shape makes no positive lift in this model, so it has no best glide angle."}
    best["note"]="Best glide angle from a 0 to 20 degree sweep in half degree steps, same coefficients as simulate."
    return best

def min_sink_angle(shape="airfoil", speed_kmh=180, scale=1.0, altitude_m=0):
    """Sweep angle for the slowest descent, which is not best glide.

    Best glide maximises lift to drag and goes farthest. Minimum
    sink maximises cl to the 3/2 power over cd, because at a fixed
    weight a higher cl means the wing can fly slower while lift
    still equals weight, and sink rate scales with cd over
    cl to the 3/2. So the minimum sink angle is higher and slower
    than best glide: it stays up longest but covers less ground.
    That is the angle for circling in weak lift or stretching time
    aloft, while best glide is the angle for reaching a field.
    Speed, scale, and altitude are accepted to match best_angle,
    but the winning angle depends only on the coefficients, since
    the comparison holds lift equal to weight and lets speed
    adjust. Shapes that make no positive lift report None instead
    of a fake optimum. Educational estimate, same coefficients as
    simulate, no wind and no turning sink penalty.
    """
    if shape not in SHAPES: raise ValueError(f'Unknown shape: {shape}')
    best = None
    glide = None
    angle = 0.0
    while angle <= 20.0:
        r = simulate(shape, speed_kmh, angle, scale, altitude_m)
        cl, cd = r["cl"], r["cd"]
        if cl > 0 and cd > 0:
            power_factor = cl ** 1.5 / cd
            if best is None or power_factor > best["_power_factor"]:
                best = {"shape": shape, "angle_deg": round(angle, 2),
                        "cl": cl, "cd": cd,
                        "lift_drag_ratio": r["lift_drag_ratio"],
                        "stall_margin_deg": r["stall_margin_deg"],
                        "_power_factor": power_factor}
            if glide is None or cl / cd > glide["_ld"]:
                glide = {"angle_deg": round(angle, 2), "cl": cl, "cd": cd,
                         "_ld": cl / cd,
                         "_power_factor": power_factor}
        angle += 0.25
    if best is None:
        return {"shape": shape, "angle_deg": None,
                "note": "This shape makes no positive lift in this model, so it has no minimum sink angle."}
    # Sink rate scales with 1 over the power factor, and speed at
    # fixed weight scales with 1 over sqrt(cl), so both ratios
    # against best glide come straight from the coefficients.
    sink_ratio = glide["_power_factor"] / best["_power_factor"]
    best["min_sink_power_factor"] = round(best.pop("_power_factor"), 2)
    best["best_glide_angle_deg"] = glide["angle_deg"]
    best["speed_ratio_vs_best_glide"] = round(
        math.sqrt(glide["cl"] / best["cl"]), 2)
    best["sink_rate_ratio_vs_best_glide"] = round(sink_ratio, 3)
    best["time_aloft_gain_pct_vs_best_glide"] = round(
        100 * (1 / sink_ratio - 1), 1)
    best["range_change_pct_vs_best_glide"] = round(
        100 * (best["lift_drag_ratio"] / glide["_ld"] - 1), 1)
    best["note"] = ("Minimum sink angle from a 0 to 20 degree sweep in "
                    "quarter degree steps, maximising cl to the 3/2 over cd "
                    "at fixed weight, so speed adjusts and the angle "
                    "does not depend on the speed slider. It stays up "
                    "longest, best glide goes farthest.")
    return best

HTML = r"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>
<title>Virtual Wind Tunnel</title><style>
body{margin:0;font-family:Arial,sans-serif;background:#0b1220;color:#eef4ff}header{padding:20px;background:#101c33}
main{max-width:1180px;margin:auto;padding:18px}.grid{display:grid;grid-template-columns:300px 1fr;gap:16px}
.card{background:#13213c;border:1px solid #29456f;border-radius:14px;padding:16px}label{display:block;margin:14px 0 5px}
input,select{width:100%;padding:10px;border-radius:8px;border:1px solid #385985;background:#0b1220;color:white}
button{background:#f5c518;border:0;padding:12px 16px;border-radius:9px;font-weight:700;cursor:pointer;margin-top:14px}
canvas{width:100%;background:linear-gradient(#10294d,#0a1830);border-radius:12px}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:14px}
.stat{background:#0e1a30;border-radius:10px;padding:12px}.big{font-size:26px;font-weight:800}.muted{color:#a9bdd8}
@media(max-width:760px){.grid{grid-template-columns:1fr}}
</style></head><body><header><h1>Virtual Wind Tunnel</h1><p class=muted>Pick a shape, change the airflow, and see streamlines, lift, drag, and stall behavior. Educational estimates, not CFD.</p></header>
<main><div class=grid><section class=card>
<label>Object</label><select id=shape>
<option value=airfoil>Airfoil wing</option><option value=jet>F/A-18 style jet</option><option value=car>Car</option>
<option value=sphere>Sphere / ball</option><option value=cylinder>Cylinder</option><option value=box>Box / brick</option></select>
<label>Wind speed <span id=speedVal></span> km/h</label><input id=speed type=range min=10 max=900 value=180>
<label>Angle of attack <span id=angleVal></span> degrees</label><input id=angle type=range min=-10 max=30 value=6>
<label>Object scale <span id=scaleVal></span>x</label><input id=scale type=range min=0.4 max=2 step=0.1 value=1>
<label>Altitude <span id=altVal></span> m</label><input id=altitude type=range min=0 max=10000 step=250 value=0>
<button onclick=run()>Run wind tunnel</button> <button onclick=downloadCsv()>Export CSV</button> <button onclick=bestAngle()>Find best glide angle</button> <button onclick=minSink()>Find minimum sink angle</button>
<p id=warning class=muted></p><p id=bestOut class=muted></p><p id=minSinkOut class=muted></p></section>
<section class=card><canvas id=view width=820 height=430></canvas><div class=stats id=stats></div></section>
</div></main><script>
let result=null;
function vals(){return{shape:shapeEl.value,speed_kmh:+speedEl.value,angle:+angleEl.value,scale:+scaleEl.value,altitude_m:+altitudeEl.value}}
const shapeEl=document.getElementById('shape'),speedEl=document.getElementById('speed'),angleEl=document.getElementById('angle'),scaleEl=document.getElementById('scale'),altitudeEl=document.getElementById('altitude');
function labels(){speedVal.textContent=speedEl.value;angleVal.textContent=angleEl.value;scaleVal.textContent=scaleEl.value;altVal.textContent=altitudeEl.value}
async function run(){labels();result=await(await fetch('/api/simulate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(vals())})).json();
stats.innerHTML=[['Drag',result.drag_n+' N'],['Drag power required',result.drag_power_kw+' kW ('+result.drag_power_hp+' hp)'],['Lift',result.lift_n+' N'],['Drag coefficient',result.cd],['Lift coefficient',result.cl],['Lift to drag ratio',result.lift_drag_ratio],['Induced drag share',(result.induced_drag_share_pct===null?'n/a':result.induced_drag_share_pct+'% ('+result.induced_drag_n+' N)')],['Mach',result.mach],['Dynamic pressure',result.dynamic_pressure_pa+' Pa'],['Reynolds number',result.reynolds.toLocaleString()],['Stall margin',(result.stall_margin_deg===null?'n/a':result.stall_margin_deg+' degrees')],['Lift curve slope',(result.lift_curve_slope_per_deg===null?'n/a':result.lift_curve_slope_per_deg+' per degree ('+result.lift_curve_slope_per_rad+' per rad, '+result.lift_slope_regime+')')],['Stall speed margin',(result.speed_ratio_vs_stall===null?'n/a':result.speed_ratio_vs_stall+'x stall speed ('+result.speed_margin_pct+'% margin, using '+result.cl_used_pct_of_max+'% of cl max '+result.cl_max+')')],['Glide sink rate',(result.sink_rate_ms===null?'n/a':result.sink_rate_ms+' m/s ('+result.sink_rate_fpm+' ft/min, '+result.glide_range_km_from_1000m+' km from 1000 m up)')],['Center of pressure',(result.center_of_pressure_pct_chord===null?'n/a':result.center_of_pressure_pct_chord+'% of chord (aerodynamic center 25%, '+result.cp_aft_of_ac_pct_chord+' points aft)')],['5 m/s gust response',(result.gust_delta_angle_deg===null?'n/a':'+'+result.gust_delta_angle_deg+' degrees, +'+result.gust_delta_lift_n+' N lift, stall margin after '+result.gust_stall_margin_after_deg+' degrees')],['Compressibility corrected lift',(result.lift_compressibility_corrected_n===null?'n/a':result.lift_compressibility_corrected_n+' N (+'+result.lift_compressibility_increase_pct+'%, factor '+result.compressibility_factor+', cl '+result.cl_compressibility_corrected+')')],['Boundary layer at rear',(result.boundary_layer_thickness_mm===null?'n/a':result.boundary_layer_thickness_mm+' mm ('+result.boundary_layer_pct_length+'% of '+result.boundary_layer_run_length_m+' m length, '+result.boundary_layer_regime+', Cf '+result.skin_friction_coefficient+')')],['Equivalent flat plate area',(result.flat_plate_area_m2===null?'n/a':result.flat_plate_area_m2+' m2 ('+result.flat_plate_area_cm2+' cm2, square about '+result.flat_plate_square_side_cm+' cm a side)')],['45 degree bank turn',(result.turn_45_radius_m===null?'n/a':result.turn_45_radius_m+' m radius, '+result.turn_45_rate_deg_s+' deg/s, '+result.turn_45_load_factor+' g, stall margin '+result.turn_45_stall_margin_deg+' degrees')]].map(x=>`<div class=stat><div class=big>${x[1]}</div>${x[0]}</div>`).join('');
warning.textContent=result.stall_warning?'Stall warning: '+result.stall_verdict+'.':(result.turn_45_stall_margin_deg!==null&&result.turn_45_stall_margin_deg<0)?'Accelerated stall warning: '+result.turn_verdict+'.':(result.stall_margin_deg!==null&&result.stall_margin_deg<=5)?'Stall margin: '+result.stall_margin_deg+' degrees left, '+result.stall_verdict+'.':result.mach>=0.8?'Transonic warning: near Mach 1 real drag rises sharply from shock waves, and these incompressible coefficients do not capture that.':result.note+' Flow regime: '+result.flow_regime+'.';draw();}
function downloadCsv(){const v=vals();location='/api/export.csv?'+new URLSearchParams(v)}
async function bestAngle(){const v=vals();const r=await(await fetch('/api/best-angle',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(v)})).json();
bestOut.textContent=r.error?r.error:(r.angle_deg===null?r.note:'Best glide angle: '+r.angle_deg+' degrees, lift to drag '+r.lift_drag_ratio+' (lift '+r.lift_n+' N, drag '+r.drag_n+' N). Try setting the angle slider there.');}
async function minSink(){const v=vals();const r=await(await fetch('/api/min-sink-angle',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(v)})).json();
minSinkOut.textContent=r.error?r.error:(r.angle_deg===null?r.note:'Minimum sink angle: '+r.angle_deg+' degrees, lift to drag '+r.lift_drag_ratio+', about '+r.time_aloft_gain_pct_vs_best_glide+'% longer aloft than best glide ('+r.best_glide_angle_deg+' degrees) but '+Math.abs(r.range_change_pct_vs_best_glide)+'% less range. Best glide goes farthest, minimum sink stays up longest.');}
function drawShape(ctx){const s=shapeEl.value,a=+angleEl.value*Math.PI/180;ctx.save();ctx.translate(410,215);ctx.rotate(-a);ctx.fillStyle='#d7e6ff';ctx.strokeStyle='#f5c518';ctx.lineWidth=3;
if(s==='sphere'){ctx.beginPath();ctx.arc(0,0,70,0,7);ctx.fill()}
else if(s==='cylinder'){ctx.fillRect(-45,-95,90,190)}
else if(s==='box'){ctx.fillRect(-95,-65,190,130)}
else if(s==='car'){ctx.beginPath();ctx.moveTo(-150,45);ctx.lineTo(-110,-5);ctx.lineTo(-45,-45);ctx.lineTo(70,-45);ctx.lineTo(130,5);ctx.lineTo(155,45);ctx.closePath();ctx.fill();ctx.fillStyle='#0b1220';[-90,90].forEach(x=>{ctx.beginPath();ctx.arc(x,55,28,0,7);ctx.fill()})}
else if(s==='jet'){ctx.beginPath();ctx.moveTo(190,0);ctx.lineTo(60,-28);ctx.lineTo(-35,-95);ctx.lineTo(-75,-30);ctx.lineTo(-165,-75);ctx.lineTo(-145,0);ctx.lineTo(-165,75);ctx.lineTo(-75,30);ctx.lineTo(-35,95);ctx.lineTo(60,28);ctx.closePath();ctx.fill()}
else{ctx.beginPath();ctx.moveTo(-170,18);ctx.quadraticCurveTo(-40,-58,175,-4);ctx.quadraticCurveTo(30,34,-170,18);ctx.fill()}
ctx.restore()}
function velocity(px,py){const obj=shapeEl.value,ang=+angleEl.value,cx=410,cy=215,dx=px-cx,dy=py-cy;let u=1,v=0;
const R=(obj==='sphere'||obj==='cylinder')?78:(obj==='box'?95:125),r2=dx*dx+dy*dy;
if(obj==='sphere'||obj==='cylinder'||obj==='box'||obj==='car'){const k=R*R/Math.max(r2,R*R*.7);u=1-k*(dx*dx-dy*dy)/Math.max(r2,1);v=-k*2*dx*dy/Math.max(r2,1);
if(dx>0){const wakeW=38+dx*.20,wake=Math.exp(-dy*dy/(2*wakeW*wakeW));u-=wake*(obj==='box'?.72:obj==='cylinder'?.62:obj==='car'?.48:.38);v+=Math.sin(dx/42+dy/22)*wake*.16;}}
else{const a=ang*Math.PI/180,stall=Math.max(0,ang-14),infl=Math.exp(-r2/42000);u+=.18*infl;v+=Math.sin(a)*1.9*infl*.55+stall*.035*Math.exp(-Math.pow(dy+25,2)/8000)*(dx>0?1:.25);
if(dx>0){const downwash=Math.exp(-Math.pow(dy-45-dx*.10,2)/8000);v+=downwash*(.18+Math.max(0,Math.sin(a))*.55);
const wake=Math.exp(-Math.pow(dy-24-dx*.08,2)/(2*Math.pow(32+dx*.13+stall*3,2)));u-=wake*(.10+stall*.045);v+=Math.sin(dx/36+dy/18)*wake*stall*.04;}}
return[u,v]}
function arrow(ctx,x1,y1,x2,y2,col,label){ctx.strokeStyle=col;ctx.fillStyle=col;ctx.lineWidth=4;ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();
const a=Math.atan2(y2-y1,x2-x1);ctx.beginPath();ctx.moveTo(x2,y2);ctx.lineTo(x2-14*Math.cos(a-.45),y2-14*Math.sin(a-.45));ctx.lineTo(x2-14*Math.cos(a+.45),y2-14*Math.sin(a+.45));ctx.fill();
ctx.font='bold 17px sans-serif';ctx.fillText(label,x2+8,y2)}
function frame(){const c=document.getElementById('view'),ctx=c.getContext('2d');ctx.clearRect(0,0,820,430);
const grad=ctx.createLinearGradient(0,0,820,0);grad.addColorStop(0,'#10294d');grad.addColorStop(1,'#0a1830');ctx.fillStyle=grad;ctx.fillRect(0,0,820,430);
// Continuous smoke rake streamlines, traced across the whole tunnel through the velocity field.
// Green is smooth faster flow. Red is the slow separated drag wake. This is an educational model, not CFD.
const dash=(performance.now()/30)%36;
for(let row=0;row<24;row++){let px=-10,py=16+row*17.5,prevx=px,prevy=py;
for(let step=0;step<220&&px<840;step++){const vv=velocity(px,py),mag=Math.hypot(vv[0],vv[1])||1,ds=7;
const nx=px+vv[0]/mag*ds,ny=py+vv[1]/mag*ds,draggy=mag<.78,phase=((step*ds+dash)%36)<26;
ctx.strokeStyle=draggy?'rgba(248,113,113,.97)':'rgba(74,222,128,.95)';ctx.lineWidth=draggy?4:3;ctx.globalAlpha=phase?1:.30;
ctx.beginPath();ctx.moveTo(prevx,prevy);ctx.lineTo(nx,ny);ctx.stroke();ctx.globalAlpha=1;
prevx=px;prevy=py;px=nx;py=ny;if(py<-20||py>450)break;}}
drawShape(ctx);
if(result&&result.lift_n>10)arrow(ctx,410,180,410,Math.max(35,180-Math.min(120,result.lift_n/22)),'#4ade80','LIFT');
if(result)arrow(ctx,470,255,470+Math.min(190,40+result.drag_n/30),255,'#f87171','DRAG');
ctx.fillStyle='#cbd5e1';ctx.font='bold 14px sans-serif';
ctx.fillText('continuous smoke rake streamlines: green smooth flow, red slow separated drag wake',18,414);
requestAnimationFrame(frame)}
[shapeEl,speedEl,angleEl,scaleEl,altitudeEl].forEach(e=>e.addEventListener('input',run));run();frame();
</script></body></html>"""

@app.get("/")
def index(): return HTML

@app.post("/api/simulate")
def api_simulate():
    b = request.get_json(force=True)
    try:
        return jsonify(simulate(b.get("shape", "airfoil"), b.get("speed_kmh", 120),
                                b.get("angle", 6), b.get("scale", 1), b.get("altitude_m", 0)))
    except (TypeError, ValueError) as exc:
        return jsonify(error=str(exc)), 400

@app.post("/api/best-angle")
def api_best_angle():
    b = request.get_json(force=True)
    try:
        return jsonify(best_angle(b.get("shape", "airfoil"), b.get("speed_kmh", 180),
                                  b.get("scale", 1), b.get("altitude_m", 0)))
    except (TypeError, ValueError) as exc:
        return jsonify(error=str(exc)), 400

@app.post("/api/min-sink-angle")
def api_min_sink_angle():
    b = request.get_json(force=True)
    try:
        return jsonify(min_sink_angle(b.get("shape", "airfoil"), b.get("speed_kmh", 180),
                                      b.get("scale", 1), b.get("altitude_m", 0)))
    except (TypeError, ValueError) as exc:
        return jsonify(error=str(exc)), 400

@app.get("/api/export.csv")
def export_csv():
    r = simulate(request.args.get("shape", "airfoil"), request.args.get("speed_kmh", 120),
                 request.args.get("angle", 6), request.args.get("scale", 1), request.args.get("altitude_m", 0))
    out = io.StringIO(); w = csv.writer(out); w.writerow(r.keys()); w.writerow(r.values())
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=wind_tunnel_result.csv"})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5006)
