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
