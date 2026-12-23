from app import simulate, app
def test_airfoil_lift_and_stall():
    low=simulate('airfoil',180,6); high=simulate('airfoil',180,22)
    assert low['lift_n']>0 and high['stall_warning'] and high['cd']>low['cd']
def test_drag_scales_with_speed():
    a=simulate('sphere',100,0); b=simulate('sphere',200,0)
    assert 3.8 < b['drag_n']/a['drag_n'] < 4.2
def test_api():
    c=app.test_client(); assert c.get('/').status_code==200
    r=c.post('/api/simulate',json={'shape':'jet','speed_kmh':500,'angle':8}).get_json()
    assert r['drag_n']>0 and r['lift_n']>0
    assert c.get('/api/export.csv?shape=car&speed_kmh=100').status_code==200

def test_stall_is_symmetric_and_sphere_ignores_angle():
    assert simulate('airfoil',180,-22)['stall_warning']
    assert simulate('airfoil',180,-22)['lift_n'] < 0
    assert simulate('sphere',180,0)['cd']==simulate('sphere',180,30)['cd']

def test_unknown_shape_is_rejected():
    import pytest
    with pytest.raises(ValueError):
        simulate('banana',180,6)
