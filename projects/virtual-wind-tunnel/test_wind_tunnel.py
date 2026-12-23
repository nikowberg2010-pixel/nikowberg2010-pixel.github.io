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

def test_mach_and_lift_drag_ratio():
    from app import speed_of_sound_ms
    assert 339 < speed_of_sound_ms(0) < 341
    assert speed_of_sound_ms(10000) < speed_of_sound_ms(0)
    low=simulate('airfoil',180,6)
    assert low['mach']<0.2 and low['flow_regime']=='subsonic'
    assert low['lift_drag_ratio']>10
    # Same true airspeed at altitude is a higher Mach number in colder air.
    sea=simulate('airfoil',900,6,1,0); high=simulate('airfoil',900,6,1,10000)
    assert high['mach']>sea['mach']
    assert high['flow_regime'].startswith('transonic')
    assert simulate('sphere',180,0)['lift_drag_ratio']==0

def test_non_finite_input_is_rejected():
    import pytest
    with pytest.raises(ValueError):
        simulate('airfoil',float('nan'),6)
    with pytest.raises(ValueError):
        simulate('airfoil',180,float('inf'))

def test_best_glide_angle_sweep():
    from app import best_angle, simulate
    wing=best_angle('airfoil',180)
    # Thin airfoil theory puts peak lift to drag near 5 degrees, before stall.
    assert 3.5 <= wing['angle_deg'] <= 6.0
    assert wing['lift_drag_ratio']>15 and not wing['stall_warning']
    # It really is the peak: neighbours and the stall region are worse.
    for other in (0.5, 2, 10, 16, 20):
        assert simulate('airfoil',180,other)['lift_drag_ratio'] < wing['lift_drag_ratio']
    jet=best_angle('jet',500)
    assert 5.5 <= jet['angle_deg'] <= 8.5 and jet['lift_drag_ratio']>8
    # Non lifting shapes report no optimum instead of inventing one.
    for shape in ('sphere','box','cylinder','car'):
        assert best_angle(shape,180)['angle_deg'] is None
    import pytest
    with pytest.raises(ValueError):
        best_angle('banana',180)
    # API route agrees with the function.
    c=app.test_client()
    r=c.post('/api/best-angle',json={'shape':'airfoil','speed_kmh':180}).get_json()
    assert r['angle_deg']==wing['angle_deg']
    assert c.post('/api/best-angle',json={'shape':'banana'}).status_code==400

def test_reynolds_regime_labels():
    from app import reynolds_regime
    assert 'laminar' in reynolds_regime(50000,'airfoil')
    assert 'drag crisis' in reynolds_regime(300000,'sphere')
    assert 'transitional' in reynolds_regime(300000,'airfoil')
    assert 'turbulent' in reynolds_regime(2000000,'jet')
    r=simulate('sphere',60,0)
    assert r['reynolds_regime']

def test_stall_margin_readout():
    from app import simulate, stall_margin
    # Airfoil stalls at 15 degrees in this model, jet at 18.
    cruise=simulate('airfoil',180,6)
    assert cruise['stall_angle_deg']==15 and cruise['stall_margin_deg']==9
    assert 'comfortable' in cruise['stall_verdict'] and not cruise['stall_warning']
    near=simulate('airfoil',180,13.5)
    assert near['stall_margin_deg']==1.5 and 'near stall' in near['stall_verdict']
    assert not near['stall_warning']
    thin=simulate('airfoil',180,11)
    assert thin['stall_margin_deg']==4 and 'approaching stall' in thin['stall_verdict']
    stalled=simulate('airfoil',180,20)
    assert stalled['stall_margin_deg']==-5 and stalled['stall_warning']
    assert stalled['stall_verdict'].startswith('stalled')
    # Symmetric: negative angle eats the same margin.
    assert simulate('airfoil',180,-13.5)['stall_margin_deg']==1.5
    # Jet gets its higher stall angle, so 16 degrees is near stall, not past it.
    jet=simulate('jet',500,16)
    assert jet['stall_angle_deg']==18 and jet['stall_margin_deg']==2
    assert not jet['stall_warning'] and simulate('jet',500,20)['stall_warning']
    # Non lifting shapes honestly report no margin.
    for shape in ('sphere','box','cylinder','car'):
        r=simulate(shape,180,10)
        assert r['stall_margin_deg'] is None and r['stall_angle_deg'] is None
    assert stall_margin('airfoil',15)['stall_margin_deg']==0
    # API carries it too.
    c=app.test_client()
    r=c.post('/api/simulate',json={'shape':'airfoil','speed_kmh':180,'angle':13}).get_json()
    assert r['stall_margin_deg']==2 and 'near stall' in r['stall_verdict']

def test_drag_power_required():
    from app import drag_power, simulate
    # P = drag times speed, hp conversion at 745.7 watts per hp.
    p=drag_power(100,50)
    assert p['drag_power_w']==5000 and p['drag_power_kw']==5
    assert abs(p['drag_power_hp']-5000/745.7)<0.01
    r=simulate('airfoil',180,6)
    assert abs(r['drag_power_w']-r['drag_n']*r['speed_ms'])<5
    assert r['drag_power_kw']>0 and r['drag_power_hp']>0
    # Drag grows with speed squared, so drag power grows with speed
    # cubed. Doubling speed takes about eight times the power.
    slow=simulate('sphere',100,0); fast=simulate('sphere',200,0)
    assert 7.5 < fast['drag_power_w']/slow['drag_power_w'] < 8.5
    # A bluff car needs far more power than a wing at the same speed.
    assert simulate('car',180,0)['drag_power_w']>simulate('airfoil',180,6)['drag_power_w']*5
    import pytest
    with pytest.raises(ValueError):
        drag_power(-1,50)
    # API carries it too.
    c=app.test_client()
    api=c.post('/api/simulate',json={'shape':'car','speed_kmh':100,'angle':0}).get_json()
    assert api['drag_power_kw']>0 and 'drag power' in api['note'].lower()

def test_induced_drag_share():
    from app import induced_drag, simulate
    # Airfoil at 180 km/h, 6 degrees: cl about 0.66, so induced cd is
    # 0.045 * cl^2, well over half of total cd. Lift is expensive here.
    r=simulate('airfoil',180,6)
    assert abs(r['induced_drag_coefficient']-0.045*r['cl']**2)<0.001
    assert 55 < r['induced_drag_share_pct'] < 70
    assert 'dominates' in r['induced_drag_verdict']
    assert abs(r['induced_drag_n']-r['drag_n']*r['induced_drag_share_pct']/100)<1
    # Near zero lift there is almost no induced drag.
    flat=simulate('airfoil',180,0.5)
    assert flat['induced_drag_share_pct']<10
    assert 'profile drag dominates' in flat['induced_drag_verdict']
    # Share grows with angle before stall, since it follows cl squared.
    assert simulate('airfoil',180,10)['induced_drag_share_pct']>r['induced_drag_share_pct']
    # Jet uses its own larger k, matching its coefficient model.
    jet=simulate('jet',500,8)
    assert abs(jet['induced_drag_coefficient']-0.08*jet['cl']**2)<0.001
    assert jet['induced_drag_share_pct']>50
    # Non lifting shapes honestly report no readout.
    for shape in ('sphere','box','cylinder','car'):
        out=simulate(shape,180,10)
        assert out['induced_drag_share_pct'] is None
        assert out['induced_drag_n'] is None
    assert induced_drag('airfoil',0,0,100,1)['induced_drag_share_pct'] is None
    # API carries it too.
    c=app.test_client()
    api=c.post('/api/simulate',json={'shape':'airfoil','speed_kmh':180,'angle':6}).get_json()
    assert api['induced_drag_share_pct']==r['induced_drag_share_pct']
