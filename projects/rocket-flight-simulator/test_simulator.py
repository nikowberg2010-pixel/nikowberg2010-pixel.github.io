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
