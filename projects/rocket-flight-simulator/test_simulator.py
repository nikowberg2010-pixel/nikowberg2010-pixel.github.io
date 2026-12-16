from app import DEFAULTS, simulate
def test_default_rocket_flies_and_lands():
    result=simulate(DEFAULTS)
    assert result['summary']['apogee_m']>50
    assert result['rows'][-1]['y']==0
