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
