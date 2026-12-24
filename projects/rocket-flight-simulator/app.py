"""Rocket Flight Simulator. Run python app.py, open http://127.0.0.1:5001"""
import csv, io, math
from flask import Flask, jsonify, request, send_file
app = Flask(__name__)
VERSION = '2026-12-23 wind landing dispersion'

def landing_assessment(landing_speed_ms, parachute_area):
    """Verdict for touchdown speed. Model rockets aim to land under about
    5 m/s so fins and body survive; above 8 m/s damage is likely."""
    if landing_speed_ms is None:
        return 'no landing recorded'
    if parachute_area <= 0:
        return 'unsafe, no parachute area'
    if landing_speed_ms <= 5:
        return 'safe landing speed'
    if landing_speed_ms <= 8:
        return 'hard landing, damage possible'
    return 'unsafe landing speed, use a bigger parachute'

def rail_exit(p, rail_length_m=1.0):
    """Speed leaving the launch rail, ignoring drag over that short run.

    Fins only steer once air flows over them, so a slow rail exit means
    the rocket can weathercock or tip before it is stable. Model rocket
    guidance commonly aims for roughly 10 m/s or more off the rail.
    Acceleration along the rail is thrust over mass minus the gravity
    component along the launch angle.
    """
    if not 0.3 <= rail_length_m <= 5:
        raise ValueError('Rail length must be between 0.3 and 5 metres.')
    mass = p['dry_mass'] + p['prop_mass']
    accel = p['thrust'] / mass - 9.81 * math.sin(math.radians(p['angle']))
    if accel <= 0:
        return {'rail_length_m': rail_length_m, 'rail_exit_speed_ms': 0.0,
                'rail_exit_verdict': 'will not leave the rail, thrust cannot beat gravity'}
    speed = math.sqrt(2 * accel * rail_length_m)
    verdict = ('healthy rail exit speed' if speed >= 10 else
               'slow rail exit, weathercock risk in wind, use a longer rail or more thrust'
               if speed >= 6 else
               'very slow rail exit, likely to tip or weathercock, do not fly like this')
    return {'rail_length_m': rail_length_m, 'rail_exit_speed_ms': round(speed, 1),
            'rail_exit_verdict': verdict}

def ejection_assessment(deploy_speed_ms, timing_s):
    """Verdict for when the parachute opens.

    timing_s is deploy time minus apogee time, so negative means the
    chute opened while still climbing and positive means it opened on
    the way down. What tears a canopy or snaps a shock cord is speed at
    deployment, not timing by itself, so speed sets the verdict and the
    timing only explains why. Near apogee the rocket is nearly stopped,
    which is why real ejection delays are chosen to fire close to it.
    """
    if deploy_speed_ms is None:
        return 'parachute never deployed before touchdown'
    when = ('before apogee, while still climbing' if timing_s < -0.5 else
            'after apogee, on the way down' if timing_s > 0.5 else 'right at apogee')
    if deploy_speed_ms <= 8:
        return f'gentle deployment {when}'
    if deploy_speed_ms <= 15:
        return f'firm deployment {when}, canopy and shock cord will feel it'
    return f'violent deployment {when}, high risk of a torn canopy or zippered body tube, change the ejection delay'

def parachute_opening_shock(dry_mass_kg, parachute_cd, parachute_area_m2,
                            deploy_rel_speed_ms, deploy_altitude_m):
    """Estimated peak force when the parachute opens.

    The ejection verdict rates deploy speed, but speed alone does not
    say what the shock cord, canopy and body tube actually feel. If
    the canopy were instantly fully open, drag at deploy speed would
    be one half rho v squared Cd A, with rho at deploy altitude and
    v measured relative to the air so wind counts. Dividing that
    force by dry weight gives the opening load in g, and dividing by
    gravity gives the equivalent hanging mass, the weight that force
    could hold up. Force grows with speed squared, so deploying at
    twice the speed hits four times as hard, which is why a delay
    that is only a few seconds off can zipper a body tube. This is
    an upper bound estimate: a real canopy inflates over a fraction
    of a second rather than instantly, so the true peak is lower,
    and how much lower depends on canopy design and packing. Bands
    are a rough guide for a light model airframe, not a rating for
    any particular shock cord or canopy.
    """
    empty={'opening_shock_force_n':None,'opening_shock_g':None,
           'opening_shock_equivalent_kg':None,'opening_shock_verdict':None}
    if deploy_rel_speed_ms is None or deploy_altitude_m is None:
        return {**empty,'opening_shock_verdict':
                'parachute never deployed, so there is no opening shock to report'}
    if parachute_area_m2<=0 or parachute_cd<=0:
        return {**empty,'opening_shock_verdict':
                'no parachute area or drag coefficient, so there is no canopy to take an opening shock'}
    if dry_mass_kg<=0:
        return empty
    rho=1.225*math.exp(-max(deploy_altitude_m,0)/8500)
    force=0.5*rho*deploy_rel_speed_ms**2*parachute_cd*parachute_area_m2
    g_load=force/(dry_mass_kg*9.81)
    verdict=('gentle opening shock estimate, canopy and shock cord should shrug this off'
             if g_load<=3 else
             'firm opening shock estimate, shock cord and canopy attachment will feel it'
             if g_load<=10 else
             'hard opening shock estimate, a torn canopy or zippered body tube is a real risk, fix the ejection delay'
             if g_load<=25 else
             'severe opening shock estimate, far beyond what a light model airframe survives, fix the ejection delay')
    return {'opening_shock_force_n':round(force,1),
            'opening_shock_g':round(g_load,1),
            'opening_shock_equivalent_kg':round(force/9.81,1),
            'opening_shock_verdict':verdict}

def burnout_summary(burn_time_s, burnout_altitude_m, burnout_speed_ms,
                    apogee_m, apogee_time_s):
    """What the motor contributed versus what coasting added.

    Burnout is the moment thrust stops. Everything above that altitude
    was gained by coasting on the speed the motor had already built, so
    the coast share of apogee shows how much of the flight height is
    momentum rather than powered climb. A high coast share is normal
    for a short, punchy motor. It also sets the ejection delay problem,
    because the rocket keeps climbing for seconds after the motor stops.
    """
    if burnout_altitude_m is None or apogee_m <= 0:
        return {'burnout_time_s': None, 'burnout_altitude_m': None,
                'burnout_speed_ms': None, 'coast_altitude_gain_m': None,
                'coast_share_of_apogee_pct': None,
                'coast_time_to_apogee_s': None}
    gain = max(0.0, apogee_m - burnout_altitude_m)
    return {'burnout_time_s': round(burn_time_s, 2),
            'burnout_altitude_m': round(burnout_altitude_m, 1),
            'burnout_speed_ms': round(burnout_speed_ms, 1),
            'coast_altitude_gain_m': round(gain, 1),
            'coast_share_of_apogee_pct': round(100 * gain / apogee_m, 1),
            'coast_time_to_apogee_s': round(apogee_time_s - burn_time_s, 1)
            if apogee_time_s is not None else None}

def flight_time_budget(apogee_time_s, flight_time_s, landed):
    """Split total flight time into ascent and descent.

    The climb to apogee takes seconds, while a parachute descent can
    take most of the flight. That split matters for recovery, because
    every extra second under canopy is another second for wind to push
    the rocket away from the pad. A bigger parachute lands softer but
    stays up longer, so descent duration is the cost side of that trade.
    Descent here runs from apogee to touchdown, whether or not the
    parachute deployed on time.
    """
    if not landed or apogee_time_s is None or flight_time_s <= 0:
        return {'ascent_time_s': None, 'descent_duration_s': None,
                'descent_share_of_flight_pct': None}
    descent = max(0.0, flight_time_s - apogee_time_s)
    return {'ascent_time_s': round(apogee_time_s, 1),
            'descent_duration_s': round(descent, 1),
            'descent_share_of_flight_pct': round(100 * descent / flight_time_s, 1)}

def parachute_sizing(dry_mass_kg, parachute_cd, parachute_area_m2, target_ms=5.0):
    """Canopy size needed for a chosen touchdown speed.

    The landing verdict says whether the current canopy is big enough.
    This answers the next question, how big it needs to be. At terminal
    velocity drag equals weight, so area equals 2 m g over rho Cd v
    squared, using sea level air density like the terminal speed
    prediction. Diameter assumes a round canopy, so it is the size to
    cut or buy, while area is what the physics actually uses. The
    default 5 m/s target matches the safe landing threshold.
    """
    if dry_mass_kg <= 0 or parachute_cd <= 0 or target_ms <= 0:
        return {'recommended_parachute_area_m2': None,
                'recommended_parachute_diameter_m': None,
                'parachute_target_ms': target_ms,
                'parachute_meets_target': None}
    area = 2 * dry_mass_kg * 9.81 / (1.225 * parachute_cd * target_ms ** 2)
    return {'recommended_parachute_area_m2': round(area, 3),
            'recommended_parachute_diameter_m': round(math.sqrt(4 * area / math.pi), 2),
            'parachute_target_ms': target_ms,
            'parachute_meets_target': parachute_area_m2 >= area}

def delta_v_budget(p, max_speed_ms):
    """Ideal delta-v from the rocket equation versus speed actually reached.

    The motor inputs imply an exhaust velocity: average thrust divided
    by propellant mass flow (propellant mass over burn time). Dividing
    by gravity gives an implied specific impulse, the efficiency number
    printed for real motors. The rocket equation, exhaust velocity
    times the log of wet over dry mass, is the speed gain available in
    empty space with no gravity or drag. The gap between that ideal
    and the fastest speed this flight actually reached is what gravity,
    drag and the launch angle cost. It is an estimate, because it
    treats thrust as constant and assumes all propellant is expelled
    during the burn.
    """
    empty = {'ideal_delta_v_ms': None, 'implied_specific_impulse_s': None,
             'delta_v_loss_ms': None, 'delta_v_efficiency_pct': None}
    if p['prop_mass'] <= 0 or p['thrust'] <= 0 or p['burn_time'] <= 0 or p['dry_mass'] <= 0:
        return empty
    exhaust_velocity = p['thrust'] / (p['prop_mass'] / p['burn_time'])
    ideal = exhaust_velocity * math.log((p['dry_mass'] + p['prop_mass']) / p['dry_mass'])
    return {'ideal_delta_v_ms': round(ideal, 1),
            'implied_specific_impulse_s': round(exhaust_velocity / 9.81),
            'delta_v_loss_ms': round(ideal - max_speed_ms, 1),
            'delta_v_efficiency_pct': round(100 * max_speed_ms / ideal, 1)}

def delta_v_loss_split(gravity_loss_ms, drag_loss_ms):
    """Which thief took the delta-v, gravity or drag, during the burn.

    The delta-v budget says how much of the ideal speed survived, but
    not who took the rest, and the fix depends on the culprit. Gravity
    loss is the integral of gravity along the flight path while the
    motor burns, so a slow, long burn pays more of it just staying in
    the air. Drag loss is the integral of drag deceleration along the
    velocity, so a blunt or wide body pays more of it. A punchier
    motor shortens the burn and cuts gravity loss, while a sleeker
    body cuts drag loss, and confusing the two wastes the redesign.
    Both integrals run only while thrust is on, because that is the
    window the ideal delta-v is being spent in, and they should add
    up to roughly the budget loss, with a small residual from thrust
    not pointing exactly along the velocity early in the flight and
    from the numeric step size. Estimate only, same constant thrust
    model as the rest of the simulator.
    """
    empty={'gravity_loss_ms':None,'drag_loss_ms':None,
           'gravity_loss_share_pct':None,'drag_loss_share_pct':None,
           'delta_v_loss_verdict':None}
    if gravity_loss_ms is None or drag_loss_ms is None:
        return empty
    total=gravity_loss_ms+drag_loss_ms
    if total<=0:
        return empty
    gravity_share=100*gravity_loss_ms/total
    drag_share=100*drag_loss_ms/total
    verdict=('gravity is the bigger delta-v thief, a punchier motor or shorter burn wastes less just staying in the air'
             if gravity_share>=65 else
             'drag is the bigger delta-v thief, a sleeker or narrower body wastes less pushing air aside'
             if drag_share>=65 else
             'gravity and drag split the delta-v loss, so both a punchier motor and a sleeker body would help')
    return {'gravity_loss_ms':round(gravity_loss_ms,1),
            'drag_loss_ms':round(drag_loss_ms,1),
            'gravity_loss_share_pct':round(gravity_share,1),
            'drag_loss_share_pct':round(drag_share,1),
            'delta_v_loss_verdict':verdict}

def motor_class(p):
    """Total impulse and the model rocket motor class letter it falls in.

    Total impulse is average thrust times burn time, in newton seconds.
    It is the number motor classes are built on: each letter doubles the
    impulse range of the one before, so an F motor holds twice the total
    push of an E. Average thrust alone does not say this, because a weak
    motor burning for a long time can out push a strong short one. Class
    ranges here follow the standard model rocket lettering, where A tops
    out at 2.5 newton seconds and H, the start of high power, begins
    above 160. This treats thrust as constant at the average value, same
    as the rest of the simulator.
    """
    empty={'total_impulse_ns':None,'motor_class':None,'motor_class_range_ns':None}
    if p['prop_mass']<=0 or p['thrust']<=0 or p['burn_time']<=0:
        return empty
    impulse=p['thrust']*p['burn_time']
    if impulse<=0.625:
        letter,low,high='1/4A',0.0,0.625
    elif impulse<=1.25:
        letter,low,high='1/2A',0.625,1.25
    else:
        # A is 1.25 to 2.5, and every letter after doubles the range.
        index=int(math.ceil(math.log2(impulse/2.5)))
        letter=chr(ord('A')+index) if index<26 else 'beyond Z'
        high=2.5*2**index; low=high/2
    return {'total_impulse_ns':round(impulse,1),'motor_class':letter,
            'motor_class_range_ns':f'{low:g} to {high:g}'}

def landing_energy(dry_mass_kg, landing_speed_ms):
    """Kinetic energy at touchdown, and the drop height it matches.

    Landing speed alone hides mass. A heavy rocket at 6 m/s hits the
    ground far harder than a light one at the same speed, because the
    energy the fins, body tube and ground have to absorb is one half
    mass times speed squared. The equivalent drop height turns that
    back into something you can picture: dropping the same rocket from
    that height in still air reaches the same speed, since height is
    speed squared over 2 g. It uses total touchdown speed, so wind
    driven ground speed counts too, and dry mass, because the
    propellant is gone by landing. Estimate only: how that energy
    spreads through the airframe, and whether the ground is grass or
    concrete, decides the actual damage.
    """
    empty={'landing_energy_j':None,'landing_equivalent_drop_m':None,
           'landing_energy_verdict':None}
    if landing_speed_ms is None or dry_mass_kg<=0:
        return empty
    energy=0.5*dry_mass_kg*landing_speed_ms**2
    drop=landing_speed_ms**2/(2*9.81)
    # Bands line up with the landing speed verdict: 5 m/s is a drop of
    # about 1.3 m, roughly waist height, and 8 m/s is about 3.3 m,
    # roughly a one storey roof edge.
    verdict=('gentle touchdown energy, like a drop from about waist height or less'
             if landing_speed_ms<=5 else
             'firm touchdown energy, like a drop from above head height, fins can snap'
             if landing_speed_ms<=8 else
             'severe touchdown energy, like a drop from a roof edge or higher, expect damage')
    return {'landing_energy_j':round(energy,1),
            'landing_equivalent_drop_m':round(drop,2),
            'landing_energy_verdict':verdict}

def max_q_summary(max_q_pa, max_q_altitude_m, max_q_time_s):
    """Peak dynamic pressure on ascent, where air loads are worst.

    Dynamic pressure is one half air density times speed relative to
    the air squared. It is the pressure scale the nose, fins and body
    tube have to push through, so it sets fin flutter and airframe
    load risk in a way top speed alone does not: the same speed low
    down, where air is dense, loads the rocket far harder than it
    would higher up. For a model rocket the peak usually comes near
    burnout, while the motor is still pushing speed up in thick air.
    Bands here are a rough guide for a light model airframe, not a
    structural rating, because fin material and attachment decide
    what a real rocket survives. Ascent only: a parachute descent is
    slow, and a no parachute fall is already covered by the landing
    verdicts.
    """
    empty={'max_q_kpa':None,'max_q_altitude_m':None,'max_q_time_s':None,
           'max_q_verdict':None}
    if max_q_pa is None or max_q_pa<=0:
        return empty
    verdict=('gentle air loads, a light model airframe should shrug this off'
             if max_q_pa<5000 else
             'firm air loads, fins and nose cone will feel this, check fin attachment'
             if max_q_pa<15000 else
             'severe air loads for a model airframe, fin flutter or a stripped fin is a real risk, use a gentler motor')
    return {'max_q_kpa':round(max_q_pa/1000,2),
            'max_q_altitude_m':round(max_q_altitude_m,1),
            'max_q_time_s':round(max_q_time_s,2),
            'max_q_verdict':verdict}

def peak_g_summary(peak_g, peak_g_time_s, peak_g_altitude_m):
    """Hardest push the airframe and payload feel before deployment.

    This is proper acceleration, thrust minus drag over current mass,
    divided by gravity, so it is the load an altimeter, camera or
    battery strap actually feels rather than the net climb rate.
    Thrust to weight only rates the first instant on the pad. As
    propellant burns off the same thrust pushes less mass, so the
    load climbs through the burn until drag pushes back hard enough
    to cap it, and the peak can sit well after liftoff. Deployment
    is excluded on purpose, because the parachute opening shock
    estimate already covers that hit. Bands are a rough guide for
    light model rocket electronics and mounts, not a rating for any
    particular board or battery.
    """
    empty={'peak_g':None,'peak_g_time_s':None,'peak_g_altitude_m':None,
           'peak_g_verdict':None}
    if peak_g is None or peak_g<=0:
        return empty
    verdict=('gentle peak g load, onboard electronics and mounts should shrug this off'
             if peak_g<=3 else
             'firm peak g load, typical for a model rocket, secure the battery and altimeter'
             if peak_g<=6 else
             'hard peak g load, payload mounts and solder joints will feel this, use a gentler motor'
             if peak_g<=10 else
             'severe peak g load, far beyond what light mounts survive, use a much gentler motor')
    return {'peak_g':round(peak_g,1),
            'peak_g_time_s':round(peak_g_time_s,2),
            'peak_g_altitude_m':round(peak_g_altitude_m,1),
            'peak_g_verdict':verdict}

def dry_mass_sensitivity(p, base_summary):
    """Same rocket and motor at minus 10, base and plus 10 percent dry mass.

    Dry mass is the one number builders most often get wrong, because
    paint, glue, recovery gear and a heavier nose cone all add up after
    the design is done. This sweep reruns the whole flight with only
    dry mass changed, so the cost of that growth shows up in apogee,
    top speed and landing speed together. Heavier is not worse in
    every way at once in an obvious ratio: apogee and top speed fall
    because the same motor pushes more mass, while landing speed
    rises because the same parachute now carries more weight. Percent
    changes are against the base flight, computed from the rounded
    summary values shown, so the numbers on screen agree with each
    other. A variant outside simulator limits reports nulls instead
    of failing the whole flight, and a base flight that never lifts
    off has no honest percent change to report.
    """
    entries=[]
    for label,factor in (('minus 10 percent dry mass',0.9),
                         ('base dry mass',1.0),
                         ('plus 10 percent dry mass',1.1)):
        dry_mass=p['dry_mass']*factor
        if factor==1.0:
            summary=base_summary
        else:
            try:
                summary=simulate({**p,'dry_mass':dry_mass},
                                 include_sensitivity=False)['summary']
            except ValueError:
                summary=None
        entry={'label':label,'dry_mass_factor':factor,
               'dry_mass_kg':round(dry_mass,3)}
        for key in ('apogee_m','max_speed_ms','landing_speed_ms'):
            value=summary[key] if summary is not None else None
            base_value=base_summary[key]
            entry[key]=value
            entry[key+'_change_pct']=(round(100*(value-base_value)/base_value,1)
                if value is not None and base_value else None)
        entries.append(entry)
    heavier=entries[2]
    if heavier['apogee_m'] is None:
        verdict='plus 10 percent dry mass is outside simulator limits, no sweep value to report'
    elif base_summary['apogee_m'] and heavier['apogee_m']==0:
        verdict='plus 10 percent dry mass will not lift off on this motor, mass growth kills the flight'
    elif heavier['apogee_m_change_pct'] is not None:
        verdict=(f"plus 10 percent dry mass costs {abs(heavier['apogee_m_change_pct'])} percent "
                 'of apogee on the same motor, and lands faster under the same parachute')
    else:
        verdict='base flight does not lift off, so there is no sensitivity to report'
    return {'dry_mass_sensitivity':entries,
            'dry_mass_sensitivity_verdict':verdict}

def wind_landing_dispersion(p, base_summary):
    """Touchdown spread if the steady wind is off by 2 m/s either way.

    Descent drift says where the rocket lands at the wind you typed
    in, but nobody knows the wind that exactly, and it gusts. This
    reruns the same flight at 2 m/s less wind, the typed wind, and
    2 m/s more wind, and reports each touchdown point and the spread
    between the extremes, which is the recovery area you actually
    need to keep clear. The trade it exposes is real: a bigger
    parachute lands softer but stays under canopy longer, so the
    same wind error carries it over a wider spread, while a smaller
    canopy narrows the spread and lands harder. Only steady wind is
    varied, so gusts, thermals and a parachute that opens late all
    widen the real spread beyond this estimate. A variant outside
    the wind limits, or a flight with no touchdown, reports nulls
    instead of a fake spread.
    """
    entries=[]
    for label,delta in (('wind minus 2 m/s',-2.0),
                        ('typed wind',0.0),
                        ('wind plus 2 m/s',2.0)):
        wind=p['wind_speed_ms']+delta
        entry={'label':label,'wind_speed_ms':round(wind,1),
               'touchdown_range_m':None,'touchdown_change_m':None}
        if base_summary['landing_speed_ms'] is not None:
            if delta==0.0:
                summary=base_summary
            elif -20<=wind<=20:
                try:
                    summary=simulate({**p,'wind_speed_ms':wind},
                                     include_sensitivity=False,
                                     include_dispersion=False)['summary']
                except ValueError:
                    summary=None
            else:
                summary=None
            if summary is not None and summary['landing_speed_ms'] is not None:
                entry['touchdown_range_m']=summary['range_m']
                entry['touchdown_change_m']=round(
                    summary['range_m']-base_summary['range_m'],1)
        entries.append(entry)
    points=[e['touchdown_range_m'] for e in entries]
    if base_summary['landing_speed_ms'] is None:
        spread=None
        verdict=('no touchdown recorded, so there is no landing '
                 'dispersion to report')
    elif any(point is None for point in points):
        spread=None
        verdict=('a wind variant is outside simulator limits or never '
                 'lands, so no honest spread can be reported')
    else:
        spread=round(max(points)-min(points),1)
        verdict=('tight landing dispersion, a 2 m/s wind error either way '
                 'still puts touchdown in a small recovery area'
                 if spread<=50 else
                 'moderate landing dispersion, keep a clear recovery area '
                 'downwind because a 2 m/s wind error moves touchdown '
                 'by tens of metres'
                 if spread<=120 else
                 'wide landing dispersion, a 2 m/s wind error either way '
                 'spreads touchdown over a large recovery area, so check '
                 'the downwind field before flying'
                 if spread<=200 else
                 'very wide landing dispersion, the long time under canopy '
                 'lets a small wind error carry touchdown a long way, so '
                 'a smaller canopy or a calmer day narrows the search')
    return {'wind_landing_dispersion':entries,
            'wind_dispersion_spread_m':spread,
            'wind_dispersion_verdict':verdict}

def simulate(p, include_sensitivity=True, include_dispersion=True):
    # Reject degenerate inputs instead of simulating nonsense (negative drag
    # used to accelerate the rocket to billions of metres).
    # ejection_delay_s is the motor delay after burnout, like the number
    # printed on a model rocket motor. Minus 1 means electronic deployment
    # right at apogee, the old behaviour and the default.
    p={**p,'wind_speed_ms':p.get('wind_speed_ms',0),'rail_length_m':p.get('rail_length_m',1.0),
       'ejection_delay_s':p.get('ejection_delay_s',-1)}
    for key in ('dry_mass','prop_mass','thrust','burn_time','diameter','cd','angle','parachute_cd','parachute_area','wind_speed_ms','ejection_delay_s'):
        if not math.isfinite(p[key]): raise ValueError(f'{key} must be a finite number.')
    if not (p['ejection_delay_s']==-1 or 0<=p['ejection_delay_s']<=30):
        raise ValueError('Ejection delay must be -1 for apogee deployment, or 0 to 30 seconds after burnout.')
    if not -20<=p['wind_speed_ms']<=20: raise ValueError('Wind speed must be between -20 and 20 m/s (negative blows back toward the pad).')
    if p['dry_mass']<=0: raise ValueError('Dry mass must be above zero.')
    if p['prop_mass']<0 or p['thrust']<0 or p['cd']<0 or p['parachute_cd']<0 or p['parachute_area']<0:
        raise ValueError('Propellant, thrust, drag and parachute values cannot be negative.')
    if p['diameter']<=0: raise ValueError('Diameter must be above zero.')
    if p['prop_mass']>0 and p['burn_time']<=0: raise ValueError('Burn time must be above zero when there is propellant.')
    if not 45<=p['angle']<=90: raise ValueError('Launch angle must be between 45 and 90 degrees from horizontal, like a launch rail.')
    if p['thrust']>5000 or p['dry_mass']+p['prop_mass']>100 or p['diameter']>2: raise ValueError('That is outside model rocket scale for this simulator.')
    dt=0.02; t=x=y=vx=vy=0.0; angle=math.radians(p['angle']); mass=p['dry_mass']+p['prop_mass']
    rows=[]; apogee=max_speed=0; phase='powered'; landing_speed=None; landing_vertical=None; descent_start_x=None
    apogee_time=None; deploy_time=None; deploy_speed=None; deploy_altitude=None
    deploy_rel_speed=None
    burnout_altitude=None; burnout_speed=None
    max_q_pa=0.0; max_q_altitude=None; max_q_time=None
    peak_g=0.0; peak_g_altitude=None; peak_g_time=None
    gravity_loss=0.0; drag_loss=0.0
    while t < 300:
        # No propellant means no thrust, however long the burn time says.
        thrust=p['thrust'] if (t < p['burn_time'] and p['prop_mass']>0) else 0
        if thrust==0 and phase=='powered': phase='coast'
        # Deployment switches drag to the parachute. With a motor delay it
        # fires at burnout plus delay even if the rocket is still climbing
        # or already falling fast. With apogee deployment it fires as the
        # rocket tips over, which is the gentlest moment of the flight.
        if deploy_time is None and apogee>1:
            due = (vy<0 and y>1) if p['ejection_delay_s']==-1 else t>=p['burn_time']+p['ejection_delay_s']
            if due:
                deploy_time=t; deploy_speed=math.hypot(vx,vy); deploy_altitude=y
                # Opening shock is set by speed relative to the air,
                # so wind counts here even at the same ground speed.
                deploy_rel_speed=math.hypot(vx-p['wind_speed_ms'],vy)
                descent_start_x=x; phase='descent'
        # Drag acts on velocity relative to the moving air, so a steady
        # horizontal wind pushes the rocket downwind, most visibly during
        # the slow parachute descent. Positive wind blows toward +x.
        rel_vx=vx-p['wind_speed_ms']; speed=math.hypot(vx,vy)
        rel_speed=math.hypot(rel_vx,vy); area=math.pi*(p['diameter']/2)**2
        rho=1.225*math.exp(-max(y,0)/8500)
        cd=p['cd'] if phase!='descent' else p['parachute_cd']
        ref_area=area if phase!='descent' else p['parachute_area']
        drag=0.5*rho*rel_speed*rel_speed*cd*ref_area
        # Max-Q on ascent only, before deployment, using speed
        # relative to the air so wind counts the way the fins feel it.
        if phase!='descent':
            q=0.5*rho*rel_speed*rel_speed
            if q>max_q_pa: max_q_pa=q; max_q_altitude=y; max_q_time=t
        # Delta-v loss split, integrated only while the motor burns,
        # because that is when the ideal budget is being spent.
        # Gravity loss is gravity along the flight path. Drag loss is
        # drag deceleration along the velocity, so a tailwind that
        # pushes the rocket forward honestly counts as a small gain
        # rather than a loss. Before the rocket is moving, the flight
        # path is the launch angle.
        if thrust>0 and phase!='descent':
            sin_gamma=vy/speed if speed>0.1 else math.sin(angle)
            gravity_loss+=9.81*sin_gamma*dt
            if speed>0.1 and rel_speed>0.1:
                along=(rel_vx*vx+vy*vy)/(rel_speed*speed)
                drag_loss+=drag/mass*along*dt
        ux,uy=(rel_vx/rel_speed,vy/rel_speed) if rel_speed>0.1 else (math.cos(angle),math.sin(angle))
        # Thrust follows launch direction early, then velocity direction.
        tx,ty=(math.cos(angle),math.sin(angle)) if speed<20 else (vx/speed,vy/speed)
        ax=(thrust*tx-drag*ux)/mass; ay=(thrust*ty-drag*uy)/mass-9.81
        # Peak g load before deployment: proper acceleration from
        # thrust and drag only, gravity excluded, because that is
        # what the airframe and payload mounts feel. The parachute
        # opening hit is reported separately, so descent is skipped.
        if phase!='descent':
            g_load=math.hypot(ax,ay+9.81)/9.81
            if g_load>peak_g: peak_g=g_load; peak_g_altitude=y; peak_g_time=t
        vx+=ax*dt; vy+=ay*dt; x+=vx*dt; y=max(0,y+vy*dt); t+=dt
        if t<p['burn_time'] and p['prop_mass']>0: mass=max(p['dry_mass'],mass-p['prop_mass']/p['burn_time']*dt)
        if y>apogee: apogee=y; apogee_time=t
        max_speed=max(max_speed,math.hypot(vx,vy))
        # First step at or past the end of the burn is the burnout state.
        if burnout_altitude is None and p['prop_mass']>0 and t>=p['burn_time']:
            burnout_altitude=y; burnout_speed=math.hypot(vx,vy)
        # Never lifted off and the motor is done: stop instead of letting
        # gravity build up fake speed while the rocket sits on the pad.
        if apogee==0 and y==0 and (thrust==0 or t>=p['burn_time']):
            rows.append({'t':round(t,2),'x':round(x,2),'y':0,'vx':0,'vy':0,'speed':0,'phase':'no liftoff'})
            break
        if len(rows)==0 or t-rows[-1]['t']>=0.1:
            rows.append({'t':round(t,2),'x':round(x,2),'y':round(y,2),'vx':round(vx,2),'vy':round(vy,2),'speed':round(speed,2),'phase':phase})
        if t>1 and y<=0 and vy<0:
            landing_speed=math.hypot(vx,vy); landing_vertical=abs(vy)
            rows.append({'t':round(t,2),'x':round(x,2),'y':0,'vx':round(vx,2),'vy':round(vy,2),'speed':round(landing_speed,2),'phase':'landed'})
            break
    # Predicted parachute terminal velocity at sea level air density, so a
    # user can size the canopy before flying: v = sqrt(2 m g / (rho Cd A)).
    chute_terminal=None
    if p['parachute_area']>0 and p['parachute_cd']>0:
        chute_terminal=math.sqrt(2*p['dry_mass']*9.81/(1.225*p['parachute_cd']*p['parachute_area']))
    summary={'apogee_m':round(apogee,1),'max_speed_ms':round(max_speed,1),
      'max_speed_kmh':round(max_speed*3.6),'flight_time_s':round(t,1),'range_m':round(x,1),
      'landing_speed_ms':round(landing_speed,1) if landing_speed is not None else None,
      'parachute_terminal_ms':round(chute_terminal,1) if chute_terminal is not None else None,
      'landing_vertical_ms':round(landing_vertical,1) if landing_vertical is not None else None,
      # Verdict judges vertical descent rate, the part a bigger parachute
      # fixes. Horizontal touchdown speed in wind is reported above as
      # total landing speed and cannot be fixed by a bigger canopy.
      'landing_verdict':landing_assessment(landing_vertical,p['parachute_area']),
      'wind_speed_ms':p['wind_speed_ms'],
      # How far sideways the rocket travels from apogee descent start to
      # touchdown. With wind this is the recovery walk downwind.
      'descent_drift_m':round(x-descent_start_x,1) if descent_start_x is not None and landing_speed is not None else None,
      'thrust_to_weight':round(p['thrust']/((p['dry_mass']+p['prop_mass'])*9.81),2),
      'ejection_delay_s':p['ejection_delay_s'],
      'apogee_time_s':round(apogee_time,1) if apogee_time is not None else None,
      'deploy_time_s':round(deploy_time,1) if deploy_time is not None else None,
      'deploy_speed_ms':round(deploy_speed,1) if deploy_speed is not None else None,
      'deploy_altitude_m':round(deploy_altitude,1) if deploy_altitude is not None else None,
      # Negative means the chute opened before apogee, positive after it.
      'ejection_timing_s':round(deploy_time-apogee_time,1) if deploy_time is not None and apogee_time is not None else None,
      'ejection_verdict':ejection_assessment(deploy_speed,
          (deploy_time-apogee_time) if deploy_time is not None and apogee_time is not None else 0),
      **parachute_opening_shock(p['dry_mass'],p['parachute_cd'],
          p['parachute_area'],deploy_rel_speed,deploy_altitude),
      **burnout_summary(p['burn_time'],burnout_altitude,burnout_speed,apogee,apogee_time),
      **flight_time_budget(apogee_time,t,landing_speed is not None),
      **parachute_sizing(p['dry_mass'],p['parachute_cd'],p['parachute_area']),
      **delta_v_budget(p,max_speed),
      **delta_v_loss_split(gravity_loss if apogee>0 and p['prop_mass']>0 else None,
                           drag_loss if apogee>0 and p['prop_mass']>0 else None),
      **motor_class(p),
      **landing_energy(p['dry_mass'],landing_speed),
      **max_q_summary(max_q_pa if apogee>0 else None,max_q_altitude,max_q_time),
      **peak_g_summary(peak_g if apogee>0 else None,peak_g_time,peak_g_altitude),
      **rail_exit(p,p['rail_length_m'])}
    if include_sensitivity:
        summary.update(dry_mass_sensitivity(p,summary))
    else:
        # Sweep variants keep the same summary shape without recursing.
        summary.update({'dry_mass_sensitivity':None,
                        'dry_mass_sensitivity_verdict':None})
    if include_dispersion:
        summary.update(wind_landing_dispersion(p,summary))
    else:
        summary.update({'wind_landing_dispersion':None,
                        'wind_dispersion_spread_m':None,
                        'wind_dispersion_verdict':None})
    return {'rows':rows,'summary':summary}

DEFAULTS={'dry_mass':0.45,'prop_mass':0.08,'thrust':28,'burn_time':1.6,'diameter':0.066,'cd':0.55,
          'angle':88,'parachute_cd':1.4,'parachute_area':0.12,'wind_speed_ms':0,'rail_length_m':1.0,
          'ejection_delay_s':-1}
@app.get('/')
def index(): return HTML
@app.post('/api/simulate')
def api():
    p={**DEFAULTS,**request.get_json(force=True)}
    try:
        p={k:float(v) for k,v in p.items()}
        if p['dry_mass']+p['prop_mass']<=0: raise ValueError('Total mass must be above zero.')
    except (TypeError,ValueError) as exc:
        return jsonify(error=str(exc)),400
    if p['thrust']/((p['dry_mass']+p['prop_mass'])*9.81)<=1:
        return jsonify(error='Thrust to weight is 1 or less, so this rocket will not lift off. Increase thrust or reduce mass.'),400
    try: return jsonify(simulate(p))
    except ValueError as exc: return jsonify(error=str(exc)),400
@app.post('/api/export')
def export():
    rows=request.get_json(force=True).get('rows') or []
    if not rows: return jsonify(error='Run a simulation before exporting.'),400
    out=io.StringIO(); w=csv.DictWriter(out,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
    return send_file(io.BytesIO(out.getvalue().encode()),mimetype='text/csv',as_attachment=True,download_name='rocket-flight.csv')
HTML=r'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Rocket Flight Simulator</title>
<style>body{font-family:Arial;background:#0d1512;color:#eef5ef;margin:0}main{max-width:1100px;margin:auto;padding:20px}.card{background:#16241c;border:1px solid #2b4636;border-radius:14px;padding:16px;margin:14px 0}
.grid{display:grid;grid-template-columns:320px 1fr;gap:14px}@media(max-width:800px){.grid{grid-template-columns:1fr}}label{display:block;margin:10px 0}input{width:100%;padding:9px;border-radius:8px}
button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer}canvas{width:100%;background:#08110d;border-radius:10px}.stat{font-size:28px;font-weight:800}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}</style>
<main><h1>Rocket Flight Simulator</h1><p>Change the rocket, launch it, and see apogee, speed, range and the flight path. The model includes thrust, gravity, air density changing with altitude, drag, steady wind drift and parachute descent.</p>
<div class="grid"><section class="card"><h2>Rocket settings</h2><div id="fields"></div><button onclick="run()">Launch simulation</button> <button onclick="exportCsv()">Export CSV</button><p id="err"></p></section>
<section class="card"><h2>Flight path</h2><canvas id="chart" width="900" height="560"></canvas><div class="cards" id="stats"></div></section></div></main>
<script>
const defaults={dry_mass:['Dry mass kg',0.45],prop_mass:['Propellant mass kg',0.08],thrust:['Average thrust N',28],burn_time:['Burn time s',1.6],diameter:['Body diameter m',0.066],cd:['Drag coefficient',0.55],angle:['Launch angle degrees',88],parachute_cd:['Parachute drag coefficient',1.4],parachute_area:['Parachute area m2',0.12],wind_speed_ms:['Wind speed m/s (negative blows back)',0],ejection_delay_s:['Ejection delay s after burnout (-1 deploys at apogee)',-1]};
let result=null;document.getElementById('fields').innerHTML=Object.entries(defaults).map(([k,[label,v]])=>`<label>${label}<input id="${k}" type="number" step="any" value="${v}"></label>`).join('');
async function run(){const body={};Object.keys(defaults).forEach(k=>body[k]=+document.getElementById(k).value);
 const r=await fetch('/api/simulate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});result=await r.json();
 if(result.error){document.getElementById('err').textContent=result.error;return}document.getElementById('err').textContent='';draw();stats();}
function stats(){const s=result.summary;document.getElementById('stats').innerHTML=[['Apogee',s.apogee_m+' m'],['Max speed',s.max_speed_kmh+' km/h'],['Max-Q (peak air pressure on ascent)',(s.max_q_kpa===null?'n/a, no liftoff':s.max_q_kpa+' kPa at '+s.max_q_altitude_m+' m, '+s.max_q_time_s+' s in, '+s.max_q_verdict+' (rough guide, not a structural rating)')],['Peak g load before deployment',(s.peak_g===null?'n/a, no liftoff':s.peak_g+' g at '+s.peak_g_altitude_m+' m, '+s.peak_g_time_s+' s in, '+s.peak_g_verdict+' (thrust minus drag over mass, gravity excluded, rough guide)')],['Burnout altitude',(s.burnout_altitude_m===null?'n/a':s.burnout_altitude_m+' m at '+s.burnout_time_s+' s')],['Burnout speed',(s.burnout_speed_ms===null?'n/a':s.burnout_speed_ms+' m/s')],['Coast share of apogee',(s.coast_share_of_apogee_pct===null?'n/a':s.coast_share_of_apogee_pct+'% (+'+s.coast_altitude_gain_m+' m after burnout)')],['Flight time',s.flight_time_s+' s'],['Descent duration',(s.descent_duration_s===null?'n/a':s.descent_duration_s+' s ('+s.descent_share_of_flight_pct+'% of flight, ascent '+s.ascent_time_s+' s)')],['Range',s.range_m+' m'],['Thrust to weight',s.thrust_to_weight],['Motor class',(s.motor_class===null?'n/a, no propellant':s.motor_class+' class, '+s.total_impulse_ns+' N s total impulse ('+s.motor_class_range_ns+' N s), each letter doubles the push')],['Ideal delta-v (rocket equation estimate)',(s.ideal_delta_v_ms===null?'n/a, no propellant':s.ideal_delta_v_ms+' m/s, implied specific impulse about '+s.implied_specific_impulse_s+' s')],['Delta-v kept as speed',(s.delta_v_efficiency_pct===null?'n/a':s.delta_v_efficiency_pct+'%, gravity, drag and launch angle cost about '+s.delta_v_loss_ms+' m/s')],['Delta-v loss split during the burn (estimate)',(s.gravity_loss_ms===null?'n/a, no liftoff':'gravity took about '+s.gravity_loss_ms+' m/s ('+s.gravity_loss_share_pct+'%) and drag took about '+s.drag_loss_ms+' m/s ('+s.drag_loss_share_pct+'%), '+s.delta_v_loss_verdict)],['Landing speed',(s.landing_speed_ms===null?'n/a':s.landing_speed_ms+' m/s')],['Descent rate',(s.landing_vertical_ms===null?'n/a':s.landing_vertical_ms+' m/s')],['Landing verdict',s.landing_verdict],['Touchdown energy estimate',(s.landing_energy_j===null?'n/a':s.landing_energy_j+' J, like dropping it from '+s.landing_equivalent_drop_m+' m, '+s.landing_energy_verdict)],['Parachute terminal speed',(s.parachute_terminal_ms===null?'n/a':s.parachute_terminal_ms+' m/s')],['Recommended parachute for '+s.parachute_target_ms+' m/s landing',(s.recommended_parachute_area_m2===null?'n/a, set a parachute drag coefficient':s.recommended_parachute_area_m2+' m2, about '+s.recommended_parachute_diameter_m+' m across if round, at sea level air density'+(s.parachute_meets_target?', current canopy already meets it':', current canopy is smaller than this'))],['Descent drift',(s.descent_drift_m===null?'n/a':s.descent_drift_m+' m')],['Wind landing dispersion (same flight at 2 m/s less and more wind, steady wind estimate)',(s.wind_dispersion_spread_m===null?s.wind_dispersion_verdict:s.wind_landing_dispersion.map(e=>e.label+' ('+e.wind_speed_ms+' m/s): touchdown '+e.touchdown_range_m+' m ('+(e.touchdown_change_m>0?'+':'')+e.touchdown_change_m+' m)').join('; ')+'. Spread '+s.wind_dispersion_spread_m+' m, '+s.wind_dispersion_verdict)],['Rail exit speed',s.rail_exit_speed_ms+' m/s'],['Deploy speed',(s.deploy_speed_ms===null?'never deployed':s.deploy_speed_ms+' m/s')],['Ejection timing',(s.ejection_timing_s===null?'n/a':s.ejection_timing_s+' s vs apogee')],['Ejection verdict',s.ejection_verdict],['Parachute opening shock estimate (upper bound, real canopy inflates gradually)',(s.opening_shock_force_n===null?s.opening_shock_verdict:s.opening_shock_force_n+' N, about '+s.opening_shock_g+' g on the airframe, like hanging '+s.opening_shock_equivalent_kg+' kg off the shock cord, '+s.opening_shock_verdict)],['Dry mass sensitivity (same motor and parachute, only dry mass changes)',s.dry_mass_sensitivity.map(e=>e.label+' ('+e.dry_mass_kg+' kg): '+(e.apogee_m===null?'outside simulator limits':'apogee '+e.apogee_m+' m ('+(e.apogee_m_change_pct>0?'+':'')+e.apogee_m_change_pct+'%), max speed '+e.max_speed_ms+' m/s ('+(e.max_speed_ms_change_pct>0?'+':'')+e.max_speed_ms_change_pct+'%), landing '+(e.landing_speed_ms===null?'n/a':e.landing_speed_ms+' m/s ('+(e.landing_speed_ms_change_pct>0?'+':'')+e.landing_speed_ms_change_pct+'%)'))).join('; ')+'. '+s.dry_mass_sensitivity_verdict]].map(([k,v])=>`<div class="card"><div class="stat">${v}</div>${k}</div>`).join('');}
function draw(){const c=document.getElementById('chart'),x=c.getContext('2d');x.clearRect(0,0,900,560);const rows=result.rows;
 const maxX=Math.max(...rows.map(r=>r.x),10),maxY=Math.max(...rows.map(r=>r.y),10);x.strokeStyle='#466653';x.strokeRect(50,30,810,480);
 x.strokeStyle='#f5c518';x.lineWidth=4;x.beginPath();rows.forEach((r,i)=>{const px=50+r.x/maxX*810,py=510-r.y/maxY*480;i?x.lineTo(px,py):x.moveTo(px,py)});x.stroke();
 x.fillStyle='white';x.font='18px Arial';x.fillText('Range '+maxX.toFixed(0)+' m',650,545);x.fillText('Altitude '+maxY.toFixed(0)+' m',55,25);}
async function exportCsv(){const r=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)});
 const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download='rocket-flight.csv';a.click();}
run();
</script>'''
if __name__=='__main__': app.run(host='127.0.0.1',port=5001)
