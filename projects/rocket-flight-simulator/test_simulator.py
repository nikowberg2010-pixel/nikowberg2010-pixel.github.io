from app import DEFAULTS, simulate
def test_default_rocket_flies_and_lands():
    result=simulate(DEFAULTS)
    assert result['summary']['apogee_m']>50
    assert result['rows'][-1]['y']==0

def test_no_propellant_means_no_thrust():
    result=simulate({**DEFAULTS,'prop_mass':0})
    assert result['summary']['apogee_m']==0

def test_negative_drag_is_rejected():
    import pytest
    with pytest.raises(ValueError):
        simulate({**DEFAULTS,'cd':-1})

def test_default_summary_matches_portfolio_claim():
    s=simulate(DEFAULTS)['summary']
    assert s['apogee_m']==215.5 and s['max_speed_kmh']==250

def test_landing_speed_and_verdict_reported():
    from app import landing_assessment
    s=simulate(DEFAULTS)['summary']
    # Default canopy is a bit small: predicted terminal speed matches the
    # simulated touchdown speed closely, and both land in the hard band.
    assert abs(s['landing_speed_ms']-s['parachute_terminal_ms'])<0.5
    assert s['landing_verdict']=='hard landing, damage possible'
    big=simulate({**DEFAULTS,'parachute_area':0.30})['summary']
    assert big['landing_speed_ms']<=5
    assert big['landing_verdict']=='safe landing speed'
    none=simulate({**DEFAULTS,'parachute_area':0})['summary']
    assert none['parachute_terminal_ms'] is None
    assert none['landing_verdict']=='unsafe, no parachute area'
    assert landing_assessment(5,0.12)=='safe landing speed'
    assert landing_assessment(8.1,0.12).startswith('unsafe')

def test_wind_drifts_descent_downwind():
    calm=simulate(DEFAULTS)['summary']
    downwind=simulate({**DEFAULTS,'wind_speed_ms':8})['summary']
    upwind=simulate({**DEFAULTS,'wind_speed_ms':-8})['summary']
    # Calm default is unchanged, so the portfolio claim still holds.
    assert calm['apogee_m']==215.5 and abs(calm['descent_drift_m'])<10
    # A steady wind carries the parachute descent hundreds of metres,
    # in the direction the wind blows, for recovery planning.
    assert downwind['descent_drift_m']>200 and downwind['range_m']>calm['range_m']+200
    assert upwind['descent_drift_m']<-200 and upwind['range_m']<calm['range_m']-200
    # Verdict judges vertical descent rate, which wind barely changes,
    # even though total touchdown ground speed rises with wind.
    assert downwind['landing_speed_ms']>calm['landing_speed_ms']+3
    assert abs(downwind['landing_vertical_ms']-calm['landing_vertical_ms'])<0.5
    assert downwind['landing_verdict']==calm['landing_verdict']
    import pytest
    with pytest.raises(ValueError):
        simulate({**DEFAULTS,'wind_speed_ms':25})

def test_rail_exit_speed():
    from app import rail_exit
    fast=rail_exit(DEFAULTS,1.0)
    assert 9<fast['rail_exit_speed_ms']<10 and 'slow rail exit' in fast['rail_exit_verdict']
    assert 'healthy' in rail_exit({**DEFAULTS,'thrust':40},1.0)['rail_exit_verdict']
    longer=rail_exit(DEFAULTS,2.0)
    assert longer['rail_exit_speed_ms']>fast['rail_exit_speed_ms']
    weak=rail_exit({**DEFAULTS,'thrust':6},1.0)
    assert 'slow' in weak['rail_exit_verdict'] or 'will not' in weak['rail_exit_verdict']
    summary=simulate(DEFAULTS)['summary']
    assert summary['rail_exit_speed_ms']==fast['rail_exit_speed_ms']
    import pytest
    with pytest.raises(ValueError):
        rail_exit(DEFAULTS,0.1)

def test_ejection_timing_check():
    from app import ejection_assessment
    # Default electronic deployment fires at apogee, nearly stopped.
    s=simulate(DEFAULTS)['summary']
    assert s['apogee_m']==215.5
    assert abs(s['ejection_timing_s'])<0.5 and s['deploy_speed_ms']<8
    assert s['ejection_verdict'].startswith('gentle')
    # A 5 second motor delay after the 1.6 second burn also lands near
    # apogee for the default rocket, so it stays gentle.
    good=simulate({**DEFAULTS,'ejection_delay_s':5})['summary']
    assert good['deploy_speed_ms']<8 and good['ejection_verdict'].startswith('gentle')
    # Zero delay pops the chute at burnout while still climbing fast.
    early=simulate({**DEFAULTS,'ejection_delay_s':0})['summary']
    assert early['ejection_timing_s']<0 and early['deploy_speed_ms']>15
    assert 'violent' in early['ejection_verdict'] and 'before apogee' in early['ejection_verdict']
    assert early['apogee_m']<s['apogee_m']
    # Too long a delay lets it fall fast before the chute opens.
    late=simulate({**DEFAULTS,'ejection_delay_s':8})['summary']
    assert late['ejection_timing_s']>0.5 and late['deploy_speed_ms']>15
    assert 'violent' in late['ejection_verdict'] and 'after apogee' in late['ejection_verdict']
    # Way too long and it hits the ground before deploying at all.
    never=simulate({**DEFAULTS,'ejection_delay_s':20})['summary']
    assert never['deploy_speed_ms'] is None
    assert 'never deployed' in never['ejection_verdict']
    assert never['landing_speed_ms']>30
    assert ejection_assessment(10,0).startswith('firm')
    import pytest
    with pytest.raises(ValueError):
        simulate({**DEFAULTS,'ejection_delay_s':-2})

def test_burnout_readout_and_coast_share():
    from app import burnout_summary
    s=simulate(DEFAULTS)['summary']
    # Burnout is the end of the 1.6 second burn, well below apogee, and
    # most of the height is gained coasting after the motor stops.
    assert s['burnout_time_s']==1.6
    assert 0 < s['burnout_altitude_m'] < s['apogee_m']
    assert s['burnout_speed_ms']>30
    assert abs(s['burnout_altitude_m']+s['coast_altitude_gain_m']-s['apogee_m'])<0.2
    assert 50 < s['coast_share_of_apogee_pct'] < 100
    assert s['coast_time_to_apogee_s']>1
    assert abs(s['coast_time_to_apogee_s']-(s['apogee_time_s']-1.6))<0.15
    # No propellant means no burnout to report, not fake zeros.
    none=simulate({**DEFAULTS,'prop_mass':0})['summary']
    assert none['burnout_time_s'] is None
    assert none['coast_share_of_apogee_pct'] is None
    # Helper math on round numbers.
    h=burnout_summary(2,50,80,200,7)
    assert h['coast_altitude_gain_m']==150
    assert h['coast_share_of_apogee_pct']==75
    assert h['coast_time_to_apogee_s']==5

def test_descent_duration_and_share():
    from app import flight_time_budget
    s=simulate(DEFAULTS)['summary']
    # Default flight is mostly parachute descent, not ascent.
    assert s['ascent_time_s']==s['apogee_time_s']
    assert s['descent_duration_s']>s['ascent_time_s']*3
    assert 50 < s['descent_share_of_flight_pct'] < 100
    assert abs(s['ascent_time_s']+s['descent_duration_s']-s['flight_time_s'])<0.2
    # A bigger canopy lands softer but stays up much longer, which is
    # the wind drift trade this readout exists to show.
    big=simulate({**DEFAULTS,'parachute_area':0.30})['summary']
    assert big['descent_duration_s']>s['descent_duration_s']+10
    # No parachute means a fast fall and a short descent.
    none=simulate({**DEFAULTS,'parachute_area':0})['summary']
    assert none['descent_duration_s']<s['descent_duration_s']/2
    # No liftoff means no descent to report, not fake zeros.
    grounded=simulate({**DEFAULTS,'prop_mass':0})['summary']
    assert grounded['descent_duration_s'] is None
    assert grounded['descent_share_of_flight_pct'] is None
    # Helper math on round numbers.
    h=flight_time_budget(10,40,True)
    assert h['descent_duration_s']==30 and h['descent_share_of_flight_pct']==75
    assert flight_time_budget(10,40,False)['descent_duration_s'] is None

def test_parachute_sizing_recommendation():
    from app import parachute_sizing
    s=simulate(DEFAULTS)['summary']
    # Default 0.12 m2 canopy lands hard, and sizing says how big a
    # canopy a 5 m/s landing actually needs for this dry mass.
    assert s['recommended_parachute_area_m2']==0.206
    assert s['recommended_parachute_diameter_m']==0.51
    assert s['parachute_target_ms']==5.0
    assert s['parachute_meets_target'] is False
    # Flying the recommended area lands at about the target speed.
    sized=simulate({**DEFAULTS,'parachute_area':s['recommended_parachute_area_m2']})['summary']
    assert abs(sized['landing_vertical_ms']-5.0)<0.3
    assert sized['parachute_meets_target'] is True
    # A touch above the recommended area clears the safe threshold in
    # the simulation too, since sizing is a sea level estimate.
    bigger=simulate({**DEFAULTS,'parachute_area':0.22})['summary']
    assert bigger['landing_verdict']=='safe landing speed'
    # Heavier rocket or a draggier canopy shape changes the size the
    # right way, and a gentler target needs a much bigger canopy.
    assert parachute_sizing(0.9,1.4,0)['recommended_parachute_area_m2']>0.4
    assert parachute_sizing(0.45,2.8,0)['recommended_parachute_area_m2']<0.11
    assert parachute_sizing(0.45,1.4,0,target_ms=2.5)['recommended_parachute_area_m2']>0.8
    # Diameter is the round canopy with that area.
    import math
    h=parachute_sizing(0.45,1.4,0.12)
    assert abs(math.pi*(h['recommended_parachute_diameter_m']/2)**2
               -h['recommended_parachute_area_m2'])<0.01
    # No drag coefficient means no honest size, not a fake number.
    assert parachute_sizing(0.45,0,0.12)['recommended_parachute_area_m2'] is None
    assert simulate({**DEFAULTS,'parachute_cd':0})['summary']['parachute_meets_target'] is None

def test_delta_v_budget_and_implied_isp():
    from app import delta_v_budget
    s=simulate(DEFAULTS)['summary']
    # Default motor: 28 N for 1.6 s burning 0.08 kg implies exhaust
    # velocity 560 m/s, about 57 s specific impulse, and the rocket
    # equation gives 91.6 m/s ideal. The flight reaches 69.5 m/s, so
    # gravity, drag and launch angle cost about a quarter of it.
    assert s['ideal_delta_v_ms']==91.6
    assert s['implied_specific_impulse_s']==57
    assert abs(s['ideal_delta_v_ms']-s['delta_v_loss_ms']-s['max_speed_ms'])<0.2
    assert 70<s['delta_v_efficiency_pct']<80
    # Same motor, draggier body: ideal budget is unchanged because it
    # only depends on the motor and masses, but less of it survives.
    draggy=simulate({**DEFAULTS,'cd':1.5})['summary']
    assert draggy['ideal_delta_v_ms']==s['ideal_delta_v_ms']
    assert draggy['delta_v_efficiency_pct']<s['delta_v_efficiency_pct']
    assert draggy['delta_v_loss_ms']>s['delta_v_loss_ms']
    # Twice the propellant at the same mass flow keeps the same implied
    # specific impulse and raises the ideal budget, but not by double,
    # because delta-v follows the log of the mass ratio.
    bigger=simulate({**DEFAULTS,'prop_mass':0.16,'burn_time':3.2})['summary']
    assert bigger['implied_specific_impulse_s']==57
    assert s['ideal_delta_v_ms']<bigger['ideal_delta_v_ms']<2*s['ideal_delta_v_ms']
    # No propellant means no budget to report, not fake zeros.
    none=simulate({**DEFAULTS,'prop_mass':0})['summary']
    assert none['ideal_delta_v_ms'] is None
    assert none['delta_v_efficiency_pct'] is None
    # Helper math on round numbers: 100 N, 1 kg in 1 s, wet twice dry.
    h=delta_v_budget({'dry_mass':1,'prop_mass':1,'thrust':100,'burn_time':1},50)
    assert h['ideal_delta_v_ms']==69.3 and h['delta_v_loss_ms']==19.3

def test_motor_class_from_total_impulse():
    from app import motor_class
    s=simulate(DEFAULTS)['summary']
    # Default motor: 28 N average for 1.6 s is 44.8 newton seconds of
    # total impulse, squarely in F class (40 to 80). Each letter
    # doubles the range, so the same thrust for half the burn time
    # drops a full class even though liftoff thrust is unchanged.
    assert s['total_impulse_ns']==44.8
    assert s['motor_class']=='F'
    assert s['motor_class_range_ns']=='40 to 80'
    half=simulate({**DEFAULTS,'burn_time':0.8})['summary']
    assert half['total_impulse_ns']==22.4 and half['motor_class']=='E'
    # Class boundaries follow the standard lettering.
    def cls(impulse):
        return motor_class({'prop_mass':0.1,'thrust':impulse,'burn_time':1})['motor_class']
    assert cls(0.5)=='1/4A' and cls(1.0)=='1/2A' and cls(2.5)=='A'
    assert cls(2.6)=='B' and cls(10)=='C' and cls(160)=='G' and cls(161)=='H'
    # No propellant means no motor class, not a fake letter.
    none=simulate({**DEFAULTS,'prop_mass':0})['summary']
    assert none['total_impulse_ns'] is None and none['motor_class'] is None

def test_landing_energy_and_equivalent_drop():
    from app import landing_energy
    s=simulate(DEFAULTS)['summary']
    # Default rocket touches down at 6.6 m/s with 0.45 kg dry mass, so
    # the ground has to absorb about 9.7 joules, the same speed it
    # would reach dropped from about 2.2 m in still air.
    assert s['landing_energy_j']==9.7
    assert s['landing_equivalent_drop_m']==2.19
    assert s['landing_energy_verdict'].startswith('firm')
    # A bigger canopy cuts speed, and energy falls with speed squared,
    # so the drop height more than halves.
    big=simulate({**DEFAULTS,'parachute_area':0.30})['summary']
    assert big['landing_energy_j']==3.9
    assert big['landing_equivalent_drop_m']<1
    assert big['landing_energy_verdict'].startswith('gentle')
    # No parachute is not a bit worse, it is about a hundred times the
    # energy, which is the square law doing its work.
    none=simulate({**DEFAULTS,'parachute_area':0})['summary']
    assert none['landing_energy_j']>90*s['landing_energy_j']
    assert none['landing_energy_verdict'].startswith('severe')
    # Wind barely changes vertical descent rate, but total touchdown
    # speed rises, so touchdown energy more than doubles. That is why
    # this readout uses total speed while the landing verdict judges
    # the vertical part a bigger canopy can fix.
    wind=simulate({**DEFAULTS,'wind_speed_ms':8})['summary']
    assert abs(wind['landing_vertical_ms']-s['landing_vertical_ms'])<0.5
    assert wind['landing_energy_j']>2*s['landing_energy_j']
    # Same speed, twice the mass, twice the energy, same drop height.
    light=landing_energy(0.5,6)
    heavy=landing_energy(1.0,6)
    assert heavy['landing_energy_j']==2*light['landing_energy_j']
    assert heavy['landing_equivalent_drop_m']==light['landing_equivalent_drop_m']
    # Helper math on round numbers: 1 kg at 10 m/s is 50 joules and a
    # drop of about 5.1 m. No landing means no energy, not fake zeros.
    h=landing_energy(1,10)
    assert h['landing_energy_j']==50.0 and h['landing_equivalent_drop_m']==5.1
    assert landing_energy(0.45,None)['landing_energy_j'] is None
    assert landing_energy(0,5)['landing_energy_j'] is None
    grounded=simulate({**DEFAULTS,'prop_mass':0})['summary']
    assert grounded['landing_energy_j'] is None

def test_max_q_peak_air_pressure():
    from app import max_q_summary
    s=simulate(DEFAULTS)['summary']
    # Default rocket peaks at burnout, 1.6 s in at about 57 m, where
    # speed is highest and the air is still thick: about 2.94 kPa.
    assert s['max_q_kpa']==2.94
    assert s['max_q_altitude_m']==56.9
    assert s['max_q_time_s']==1.6
    assert s['max_q_verdict'].startswith('gentle')
    # Q is one half rho v squared, so it tracks the square of speed:
    # a much stronger motor multiplies air loads far faster than it
    # multiplies top speed, and trips the severe band.
    strong=simulate({**DEFAULTS,'thrust':80})['summary']
    assert strong['max_q_kpa']==22.04
    assert strong['max_q_verdict'].startswith('severe')
    assert strong['max_q_kpa']/s['max_q_kpa']>5
    # A gentler motor and a draggier body both lower the peak, even
    # though the draggier body flies the same motor.
    assert simulate({**DEFAULTS,'thrust':15})['summary']['max_q_kpa']<1
    assert simulate({**DEFAULTS,'cd':1.5})['summary']['max_q_kpa']<s['max_q_kpa']
    # Bands on round numbers, and no liftoff means no max-Q to report.
    assert max_q_summary(4000,50,1)['max_q_verdict'].startswith('gentle')
    assert max_q_summary(10000,50,1)['max_q_verdict'].startswith('firm')
    assert max_q_summary(20000,50,1)['max_q_verdict'].startswith('severe')
    assert max_q_summary(None,None,None)['max_q_kpa'] is None
    assert simulate({**DEFAULTS,'prop_mass':0})['summary']['max_q_kpa'] is None

def test_dry_mass_sensitivity_sweep():
    s=simulate(DEFAULTS)['summary']
    sweep=s['dry_mass_sensitivity']
    assert [e['dry_mass_factor'] for e in sweep]==[0.9,1.0,1.1]
    assert [e['dry_mass_kg'] for e in sweep]==[0.405,0.45,0.495]
    light,base,heavy=sweep
    # Base entry is the flight itself, not a rerun that could drift.
    assert base['apogee_m']==s['apogee_m']==215.5
    assert base['max_speed_ms']==s['max_speed_ms']
    assert base['landing_speed_ms']==s['landing_speed_ms']
    assert base['apogee_m_change_pct']==0.0
    # Default rocket: 10 percent lighter gains about 10 percent of
    # apogee, 10 percent heavier loses about 10 percent, and the
    # heavier rocket also lands faster under the same parachute.
    assert light['apogee_m']==237.1 and light['apogee_m_change_pct']==10.0
    assert light['max_speed_ms']==76.6 and light['max_speed_ms_change_pct']==10.2
    assert light['landing_speed_ms']==6.2 and light['landing_speed_ms_change_pct']==-6.1
    assert heavy['apogee_m']==194.6 and heavy['apogee_m_change_pct']==-9.7
    assert heavy['max_speed_ms']==63.4 and heavy['max_speed_ms_change_pct']==-8.8
    assert heavy['landing_speed_ms']==6.9 and heavy['landing_speed_ms_change_pct']==4.5
    assert light['apogee_m']>base['apogee_m']>heavy['apogee_m']
    assert light['landing_speed_ms']<base['landing_speed_ms']<heavy['landing_speed_ms']
    assert 'costs 9.7 percent of apogee' in s['dry_mass_sensitivity_verdict']
    # Sweep variants match flying those dry masses directly, and do
    # not recursively sweep themselves.
    direct=simulate({**DEFAULTS,'dry_mass':0.495})['summary']
    assert heavy['apogee_m']==direct['apogee_m']
    assert simulate({**DEFAULTS,'dry_mass':0.495},
                    include_sensitivity=False)['summary']['dry_mass_sensitivity'] is None
    # No propellant means no liftoff at any dry mass, and percent
    # changes against a zero apogee are nulls, not fake numbers.
    grounded=simulate({**DEFAULTS,'prop_mass':0})['summary']
    assert all(e['apogee_m']==0 for e in grounded['dry_mass_sensitivity'])
    assert all(e['apogee_m_change_pct'] is None
               for e in grounded['dry_mass_sensitivity'])
    assert 'does not lift off' in grounded['dry_mass_sensitivity_verdict']
    # A variant past the simulator mass cap reports nulls instead of
    # failing the whole flight.
    capped=simulate({**DEFAULTS,'dry_mass':95,'thrust':5000})['summary']
    assert capped['dry_mass_sensitivity'][2]['apogee_m'] is None
    assert 'outside simulator limits' in capped['dry_mass_sensitivity_verdict']

def test_parachute_opening_shock_estimate():
    from app import parachute_opening_shock
    s=simulate(DEFAULTS)['summary']
    # Default deployment at apogee is nearly stopped, so the canopy
    # opening load is a fraction of the rocket weight.
    assert s['opening_shock_force_n']==0.7
    assert s['opening_shock_g']==0.2
    assert s['opening_shock_equivalent_kg']==0.1
    assert s['opening_shock_verdict'].startswith('gentle')
    # Zero delay opens at burnout speed. Force grows with speed
    # squared, so this is hundreds of times the default load, about
    # 112 g, like hanging 50 kg off the shock cord of a 0.45 kg rocket.
    early=simulate({**DEFAULTS,'ejection_delay_s':0})['summary']
    assert early['opening_shock_force_n']==494.4
    assert early['opening_shock_g']==112.0
    assert early['opening_shock_equivalent_kg']==50.4
    assert early['opening_shock_verdict'].startswith('severe')
    # A late deployment on the way down is in between, and still hard.
    late=simulate({**DEFAULTS,'ejection_delay_s':8})['summary']
    assert late['opening_shock_force_n']==63.4
    assert late['opening_shock_g']==14.4
    assert late['opening_shock_verdict'].startswith('hard')
    # A bigger canopy lands softer but opens harder at the same deploy
    # speed, because shock force scales with canopy area too.
    big=simulate({**DEFAULTS,'ejection_delay_s':0,'parachute_area':0.30})['summary']
    assert big['opening_shock_force_n']>2*early['opening_shock_force_n']
    # Wind counts as speed relative to the air, not ground speed: in
    # an 8 m/s wind the rocket deploys moving with the air, so ground
    # deploy speed rises while opening shock stays tiny.
    wind=simulate({**DEFAULTS,'wind_speed_ms':8})['summary']
    assert wind['deploy_speed_ms']>s['deploy_speed_ms']
    assert wind['opening_shock_force_n']<s['opening_shock_force_n']
    # Never deployed and no canopy both report nulls with a reason,
    # not fake zeros.
    never=simulate({**DEFAULTS,'ejection_delay_s':20})['summary']
    assert never['opening_shock_force_n'] is None
    assert 'never deployed' in never['opening_shock_verdict']
    none=simulate({**DEFAULTS,'parachute_area':0})['summary']
    assert none['opening_shock_g'] is None
    assert 'no parachute area' in none['opening_shock_verdict']
    # Helper math on round numbers: sea level density, 10 m/s, the
    # default canopy gives about 10.3 N, about 2.3 g on 0.45 kg.
    h=parachute_opening_shock(0.45,1.4,0.12,10,0)
    assert h['opening_shock_force_n']==10.3 and h['opening_shock_g']==2.3
    # Doubling deploy speed quadruples the force, same canopy.
    fast=parachute_opening_shock(0.45,1.4,0.12,20,0)
    assert abs(fast['opening_shock_force_n']-4*h['opening_shock_force_n'])<0.2

def test_peak_g_load_before_deployment():
    from app import peak_g_summary
    s=simulate(DEFAULTS)['summary']
    # Thrust to weight only rates the pad instant (5.39). As propellant
    # burns off the same thrust pushes less mass, so the felt load
    # peaks a little higher, about 5.5 g at 0.6 s and 8.1 m, before
    # drag pushes back hard enough to cap it.
    assert s['peak_g']==5.5
    assert s['peak_g']>s['thrust_to_weight']
    assert s['peak_g_time_s']==0.6
    assert s['peak_g_altitude_m']==8.1
    assert s['peak_g_verdict'].startswith('firm')
    # A much stronger motor is a different world for the payload: 80 N
    # peaks near 15.5 g almost immediately and trips the severe band.
    strong=simulate({**DEFAULTS,'thrust':80})['summary']
    assert strong['peak_g']==15.5
    assert strong['peak_g_verdict'].startswith('severe')
    # A gentler, longer burn keeps the load low even though it still
    # flies well over 100 m.
    gentle=simulate({**DEFAULTS,'thrust':12,'burn_time':3.0})['summary']
    assert gentle['peak_g']==2.4
    assert gentle['peak_g_verdict'].startswith('gentle')
    assert gentle['apogee_m']>100
    # More drag caps the peak earlier and lower, because drag is part
    # of the proper acceleration the airframe feels.
    draggy=simulate({**DEFAULTS,'cd':1.5})['summary']
    assert draggy['peak_g']<s['peak_g']
    assert draggy['peak_g_time_s']<s['peak_g_time_s']
    # Early deployment does not inflate peak g: the parachute opening
    # hit is the opening shock estimate, reported separately.
    early=simulate({**DEFAULTS,'ejection_delay_s':0})['summary']
    assert early['peak_g']==s['peak_g']
    assert early['opening_shock_g']>100
    # No liftoff reports nulls instead of a fake load.
    grounded=simulate({**DEFAULTS,'prop_mass':0})['summary']
    assert grounded['peak_g'] is None
    assert grounded['peak_g_verdict'] is None
    assert peak_g_summary(None,None,None)['peak_g'] is None

def test_delta_v_loss_split_gravity_vs_drag():
    from app import delta_v_loss_split
    s=simulate(DEFAULTS)['summary']
    # Default 1.6 s burn: gravity along the near vertical flight path
    # takes about 15.7 m/s and drag about 6.3 m/s. Together they
    # account for the 22.1 m/s budget loss to within rounding and the
    # small thrust alignment residual, and gravity is the bigger thief.
    assert s['gravity_loss_ms']==15.7
    assert s['drag_loss_ms']==6.3
    assert s['gravity_loss_share_pct']==71.3
    assert s['drag_loss_share_pct']==28.7
    assert abs(s['gravity_loss_ms']+s['drag_loss_ms']
               -s['delta_v_loss_ms'])<0.3
    assert s['delta_v_loss_verdict'].startswith('gravity is the bigger')
    # A draggier body leaves gravity loss alone, because burn time and
    # flight path barely change, and more than doubles drag loss.
    draggy=simulate({**DEFAULTS,'cd':1.5})['summary']
    assert draggy['gravity_loss_ms']==s['gravity_loss_ms']
    assert draggy['drag_loss_ms']==14.7
    assert draggy['delta_v_loss_verdict'].startswith('gravity and drag split')
    assert abs(draggy['gravity_loss_ms']+draggy['drag_loss_ms']
               -draggy['delta_v_loss_ms'])<0.3
    # A gentler, longer burn flips the lesson the other way: nearly
    # twice the gravity loss because the motor spends 3 seconds
    # fighting gravity, and gravity takes 88.2 percent of the loss.
    gentle=simulate({**DEFAULTS,'thrust':12,'burn_time':3.0})['summary']
    assert gentle['gravity_loss_ms']==29.4
    assert gentle['gravity_loss_share_pct']==88.2
    # A much stronger motor shortens nothing here, same burn time, but
    # speed squared makes drag the dominant thief instead.
    strong=simulate({**DEFAULTS,'thrust':80})['summary']
    assert strong['drag_loss_ms']==54.3
    assert strong['drag_loss_share_pct']==77.6
    assert strong['delta_v_loss_verdict'].startswith('drag is the bigger')
    # Launching at 45 degrees pays less gravity loss, because only the
    # component along the flight path counts, at the cost of apogee.
    angled=simulate({**DEFAULTS,'angle':45})['summary']
    assert angled['gravity_loss_ms']<s['gravity_loss_ms']/1.5
    assert angled['apogee_m']<s['apogee_m']
    # No propellant means no burn and no split to report, not zeros.
    grounded=simulate({**DEFAULTS,'prop_mass':0})['summary']
    assert grounded['gravity_loss_ms'] is None
    assert grounded['drag_loss_share_pct'] is None
    assert grounded['delta_v_loss_verdict'] is None
    # Helper bands on round numbers.
    assert delta_v_loss_split(15,5)['gravity_loss_share_pct']==75.0
    assert delta_v_loss_split(5,15)['delta_v_loss_verdict'].startswith('drag')
    assert delta_v_loss_split(10,10)['delta_v_loss_verdict'].startswith('gravity and drag')
    assert delta_v_loss_split(None,None)['gravity_loss_ms'] is None

def test_wind_landing_dispersion_spread():
    s=simulate(DEFAULTS)['summary']
    # Same flight at 2 m/s less wind, typed wind, and 2 m/s more.
    # Touchdown moves from 49.2 m behind the pad to 91.4 m downwind,
    # a 140.6 m spread from wind error alone, even though the typed
    # wind is zero and the nominal touchdown is only 21.2 m out.
    entries=s['wind_landing_dispersion']
    assert [e['wind_speed_ms'] for e in entries]==[-2.0,0.0,2.0]
    assert [e['touchdown_range_m'] for e in entries]==[-49.2,21.2,91.4]
    assert entries[1]['touchdown_change_m']==0.0
    assert entries[0]['touchdown_change_m']==-70.4
    assert entries[2]['touchdown_change_m']==70.2
    assert s['wind_dispersion_spread_m']==140.6
    assert s['wind_dispersion_verdict'].startswith('wide landing dispersion')
    # Spread is max minus min of the reported touchdown points.
    points=[e['touchdown_range_m'] for e in entries]
    assert abs(s['wind_dispersion_spread_m']-(max(points)-min(points)))<0.11
    # The trade: a bigger canopy lands softer but floats longer, so
    # the same wind error spreads touchdown wider, 216.6 m, while a
    # smaller canopy narrows the spread to 102.2 m and lands harder.
    big=simulate({**DEFAULTS,'parachute_area':0.30})['summary']
    assert big['wind_dispersion_spread_m']==216.6
    assert big['landing_speed_ms']<s['landing_speed_ms']
    assert big['wind_dispersion_verdict'].startswith('very wide')
    small=simulate({**DEFAULTS,'parachute_area':0.06})['summary']
    assert small['wind_dispersion_spread_m']==102.2
    assert small['landing_speed_ms']>s['landing_speed_ms']
    assert small['wind_dispersion_verdict'].startswith('moderate')
    # Typed wind shifts all three points downwind together, spread
    # stays about the same because descent time barely changes.
    windy=simulate({**DEFAULTS,'wind_speed_ms':8})['summary']
    assert windy['wind_landing_dispersion'][1]['touchdown_range_m']==301.9
    assert abs(windy['wind_dispersion_spread_m']-140.6)<2
    # A variant past the wind limit reports a null point and no
    # spread instead of extrapolating past the simulator range.
    edge=simulate({**DEFAULTS,'wind_speed_ms':19})['summary']
    assert edge['wind_landing_dispersion'][2]['touchdown_range_m'] is None
    assert edge['wind_dispersion_spread_m'] is None
    # No liftoff means no touchdown and no dispersion, not zeros.
    grounded=simulate({**DEFAULTS,'prop_mass':0})['summary']
    assert grounded['wind_dispersion_spread_m'] is None
    assert all(e['touchdown_range_m'] is None
               for e in grounded['wind_landing_dispersion'])
    assert 'no touchdown' in grounded['wind_dispersion_verdict']
