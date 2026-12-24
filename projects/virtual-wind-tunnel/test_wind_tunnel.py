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

def test_glide_sink_rate_and_range():
    import math
    from app import glide_performance, simulate
    # Airfoil at 180 km/h (50 m/s), 6 degrees: cl about 0.66, cd about
    # 0.0315, so lift to drag is about 21 and sink is about 2.4 m/s.
    r=simulate('airfoil',180,6)
    expected_sink=r['speed_ms']*r['cd']/math.sqrt(r['cl']**2+r['cd']**2)
    assert abs(r['sink_rate_ms']-expected_sink)<0.05
    assert 2.0 < r['sink_rate_ms'] < 2.8
    assert abs(r['sink_rate_fpm']-r['sink_rate_ms']*196.85)<3
    # Range from 1000 m up is 1000 m times lift to drag, in km that is
    # just the glide ratio itself.
    assert abs(r['glide_range_km_from_1000m']-r['lift_drag_ratio'])<0.2
    assert 'small airplane' in r['glide_verdict']
    # Sink is lowest near the best glide angle at the same speed, and
    # worse both flatter (little lift) and steeper (more induced drag).
    best=simulate('airfoil',180,4.5)
    assert best['sink_rate_ms']<r['sink_rate_ms']
    assert best['sink_rate_ms']<simulate('airfoil',180,1)['sink_rate_ms']
    assert best['sink_rate_ms']<simulate('airfoil',180,12)['sink_rate_ms']
    assert best['glide_range_km_from_1000m']>r['glide_range_km_from_1000m']
    # Same angle faster means proportionally faster sink, same range:
    # glide ratio depends on coefficients, not speed, in this model.
    fast=simulate('airfoil',360,6)
    assert abs(fast['sink_rate_ms']-2*r['sink_rate_ms'])<0.1
    assert abs(fast['glide_range_km_from_1000m']-r['glide_range_km_from_1000m'])<0.2
    # A jet at speed glides steep and fast.
    jet=simulate('jet',500,8)
    assert jet['sink_rate_ms']>5 and 'very steep' in jet['glide_verdict']
    # Non lifting shapes and zero or negative lift honestly report none.
    for shape in ('sphere','box','cylinder','car'):
        out=simulate(shape,180,10)
        assert out['sink_rate_ms'] is None and out['glide_range_km_from_1000m'] is None
    for angle in (0,-6):
        out=simulate('airfoil',180,angle)
        assert out['sink_rate_ms'] is None and 'no glide' in out['glide_verdict']
    # Non finite or negative speed input is rejected, not nan output.
    import pytest
    with pytest.raises(ValueError):
        glide_performance('airfoil',float('nan'),0.03,50)
    with pytest.raises(ValueError):
        glide_performance('airfoil',0.66,0.03,float('inf'))
    with pytest.raises(ValueError):
        glide_performance('airfoil',0.66,0.03,-10)
    # API carries it too.
    c=app.test_client()
    api=c.post('/api/simulate',json={'shape':'airfoil','speed_kmh':180,'angle':6}).get_json()
    assert api['sink_rate_ms']==r['sink_rate_ms']
    assert 'glide' in api['note'].lower()

def test_banked_turn_and_accelerated_stall():
    import math
    from app import simulate, turn_performance
    # Airfoil at 180 km/h (50 m/s), 6 degrees. Load factor is
    # 1/cos(bank): 1.15 at 30 degrees, 1.41 at 45. Radius is
    # v^2/(g tan(bank)), so the steeper bank turns much tighter.
    r=simulate('airfoil',180,6)
    assert r['turn_30_load_factor']==1.15 and r['turn_45_load_factor']==1.41
    assert abs(r['turn_45_radius_m']-50**2/9.81)<2
    assert r['turn_45_radius_m']<r['turn_30_radius_m']
    assert r['turn_45_rate_deg_s']>r['turn_30_rate_deg_s']
    # Stall speed rises by sqrt(load factor), about 19 percent at 45.
    assert abs(r['turn_45_stall_speed_multiplier']-math.sqrt(1.4142))<0.01
    # Required angle scales by load factor, eating the stall margin:
    # 6 degrees wings level needs about 8.5 in a 45 degree bank.
    assert abs(r['turn_45_required_angle_deg']-6*1.4142)<0.1
    assert r['turn_45_stall_margin_deg']<r['stall_margin_deg']
    assert 'comfortable' in r['turn_verdict']
    # The accelerated stall lesson: 12 degrees is fine wings level
    # (margin 3) but a 45 degree bank needs about 17 degrees, past
    # the 15 degree stall angle, while 30 degrees of bank still fits.
    steep=simulate('airfoil',180,12)
    assert not steep['stall_warning'] and steep['stall_margin_deg']==3
    assert steep['turn_45_stall_margin_deg']<0
    assert steep['turn_30_stall_margin_deg']>0
    assert steep['turn_verdict'].startswith('accelerated stall')
    # Faster turns are wider: double speed, four times the radius,
    # half the rate, same load factor and stall margin.
    fast=simulate('airfoil',360,6)
    assert abs(fast['turn_45_radius_m']/r['turn_45_radius_m']-4)<0.05
    assert abs(fast['turn_45_rate_deg_s']-r['turn_45_rate_deg_s']/2)<0.1
    assert fast['turn_45_stall_margin_deg']==r['turn_45_stall_margin_deg']
    # Jet uses its 18 degree stall angle for the turn margin.
    jet=simulate('jet',500,8)
    assert abs(jet['turn_45_stall_margin_deg']-(18-8*1.4142))<0.1
    # Non lifting shapes and zero or negative angle report none.
    for shape in ('sphere','box','cylinder','car'):
        out=simulate(shape,180,10)
        assert out['turn_45_radius_m'] is None
        assert out['turn_45_stall_margin_deg'] is None
    for angle in (0,-6):
        out=simulate('airfoil',180,angle)
        assert out['turn_45_radius_m'] is None and 'no turn' in out['turn_verdict']
    # Already stalled wings level says so instead of blaming the bank.
    assert 'already stalled' in simulate('airfoil',180,20)['turn_verdict']
    import pytest
    with pytest.raises(ValueError):
        turn_performance('airfoil',6,float('nan'))
    with pytest.raises(ValueError):
        turn_performance('airfoil',6,-10)
    # API carries it too.
    c=app.test_client()
    api=c.post('/api/simulate',json={'shape':'airfoil','speed_kmh':180,'angle':12}).get_json()
    assert api['turn_45_stall_margin_deg']==steep['turn_45_stall_margin_deg']
    assert 'turn' in api['note'].lower()

def test_lift_curve_slope():
    import math, pytest
    from app import lift_curve_slope
    # Airfoil is thin airfoil theory: 2 pi per radian, about 0.1097
    # per degree, and the slope matches the actual Cl step between
    # 6 and 7 degrees in simulate, so readout and model agree.
    r=simulate('airfoil',180,6)
    assert r['lift_curve_slope_per_deg']==round(2*math.pi/57.29577951308232,4)
    assert r['lift_curve_slope_per_rad']==6.28
    assert abs((simulate('airfoil',180,7)['cl']-r['cl'])-r['cl_change_next_degree'])<0.005
    assert r['lift_slope_regime']=='linear lift range'
    # Past stall the slope flips negative: more angle, less lift.
    stalled=simulate('airfoil',180,20)
    assert stalled['lift_curve_slope_per_deg']==-0.06
    assert stalled['lift_curve_slope_per_rad']<0
    assert 'stalled' in stalled['lift_slope_regime']
    assert simulate('airfoil',180,21)['cl']<stalled['cl']
    # Jet slope is lower than thin airfoil, and flips at its own
    # 18 degree stall angle, not the airfoil 15.
    jet=simulate('jet',500,8)
    assert jet['lift_curve_slope_per_deg']==0.08 and jet['lift_curve_slope_per_rad']==4.58
    assert simulate('jet',500,16)['lift_curve_slope_per_deg']==0.08
    assert simulate('jet',500,25)['lift_curve_slope_per_deg']==-0.05
    # Car slope is negative by design (downforce), bluff shapes
    # report none instead of a fake zero.
    car=simulate('car',100,5)
    assert car['lift_curve_slope_per_deg']==-0.02 and 'downforce' in car['lift_slope_regime']
    for shape in ('sphere','cylinder','box'):
        out=simulate(shape,180,10)
        assert out['lift_curve_slope_per_deg'] is None
        assert out['lift_curve_slope_per_rad'] is None
    with pytest.raises(ValueError):
        lift_curve_slope('airfoil',float('nan'))
    # API carries it too.
    c=app.test_client()
    api=c.post('/api/simulate',json={'shape':'airfoil','speed_kmh':180,'angle':20}).get_json()
    assert api['lift_curve_slope_per_deg']==-0.06 and 'slope' in api['note'].lower()

def test_minimum_sink_angle():
    import pytest
    from app import min_sink_angle, best_angle
    # Minimum sink is a higher, slower angle than best glide: the
    # airfoil stays up longest near 8.25 degrees, well past its
    # roughly 4.5 degree best glide angle, at about 76 percent of
    # the best glide speed for the same weight.
    r=min_sink_angle('airfoil',180)
    assert r['angle_deg']==8.25 and r['angle_deg']>best_angle('airfoil',180)['angle_deg']
    assert r['cl']==0.905 and r['lift_drag_ratio']==18.53
    assert r['speed_ratio_vs_best_glide']==0.76
    assert r['sink_rate_ratio_vs_best_glide']==0.881
    assert r['time_aloft_gain_pct_vs_best_glide']==13.5
    assert r['range_change_pct_vs_best_glide']==-13.9
    assert r['stall_margin_deg']==6.8
    # The jet minimum sink angle is higher still, 12.25 degrees,
    # and still clear of its 18 degree stall angle.
    jet=min_sink_angle('jet',500)
    assert jet['angle_deg']==12.25 and jet['stall_margin_deg']==5.8
    assert jet['time_aloft_gain_pct_vs_best_glide']==16.0
    # At fixed weight speed adjusts, so the winning angle does not
    # depend on the speed slider, scale, or altitude.
    assert min_sink_angle('airfoil',60)['angle_deg']==8.25
    assert min_sink_angle('airfoil',600,scale=2.0,altitude_m=5000)['angle_deg']==8.25
    # Shapes with no positive lift report no angle, not a fake one.
    for shape in ('sphere','cylinder','box','car'):
        out=min_sink_angle(shape,180)
        assert out['angle_deg'] is None and 'no positive lift' in out['note']
    with pytest.raises(ValueError):
        min_sink_angle('blimp',180)
    with pytest.raises(ValueError):
        min_sink_angle('airfoil',float('nan'))
    # API carries it, and the page offers the button.
    c=app.test_client()
    api=c.post('/api/min-sink-angle',json={'shape':'airfoil','speed_kmh':180}).get_json()
    assert api['angle_deg']==8.25 and 'minimum sink' in api['note'].lower()
    assert b'Find minimum sink angle' in c.get('/').data
    # Standalone page has the self contained JS version and readout.
    from pathlib import Path
    html=Path(__file__).with_name('wind_tunnel.html').read_text()
    assert 'function minSinkAngle(obj,spKmh)' in html
    assert 'Minimum sink angle:' in html and '__wtMinSink' in html

def test_stall_speed_margin():
    import math, pytest
    from app import stall_speed_margin
    # Airfoil at 6 degrees uses cl 0.658 of cl max 1.64, exactly
    # 40 percent because cl is linear in angle up to the 15 degree
    # stall, so speed is sqrt(1 / 0.4), about 1.58 times stall.
    r=simulate('airfoil',180,6)
    assert r['cl_max']==1.64 and r['cl_used_pct_of_max']==40.0
    assert r['speed_ratio_vs_stall']==1.58 and r['speed_margin_pct']==58.1
    assert abs(r['speed_ratio_vs_stall']-math.sqrt(15/6))<0.01
    assert 'comfortable speed margin' in r['stall_speed_verdict']
    # Doubling the angle doubles cl used and cuts the margin hard:
    # 12 degrees is only 1.12 times stall speed, below the usual
    # 1.3 approach margin, and 14 degrees is nearly stalled in
    # speed terms even though a degree of angle margin remains.
    assert simulate('airfoil',180,12)['speed_ratio_vs_stall']==1.12
    assert 'thin speed margin' in simulate('airfoil',180,12)['stall_speed_verdict']
    near=simulate('airfoil',180,14)
    assert near['speed_ratio_vs_stall']==1.04 and near['stall_margin_deg']==1
    assert 'dangerously close' in near['stall_speed_verdict']
    # Speed itself does not change the ratio, only the angle does,
    # because the comparison holds weight fixed and lets speed be
    # whatever lift equals weight requires.
    assert simulate('airfoil',60,6)['speed_ratio_vs_stall']==1.58
    # Jet cl max is 0.08 times its 18 degree stall angle, 1.44, so
    # 8 degrees uses 44.4 percent and sits at 1.50 times stall.
    jet=simulate('jet',500,8)
    assert jet['cl_max']==1.44 and jet['cl_used_pct_of_max']==44.4
    assert jet['speed_ratio_vs_stall']==1.5
    # Past stall cl falls, which would fake a bigger margin, so no
    # ratio is reported. Zero lift and non lifting shapes get none.
    stalled=simulate('airfoil',180,20)
    assert stalled['speed_ratio_vs_stall'] is None
    assert 'stalled' in stalled['stall_speed_verdict']
    assert simulate('airfoil',180,0)['speed_ratio_vs_stall'] is None
    for shape in ('sphere','cylinder','box','car'):
        out=simulate(shape,180,10)
        assert out['speed_ratio_vs_stall'] is None and out['cl_max'] is None
    with pytest.raises(ValueError):
        stall_speed_margin('airfoil',6,float('nan'))
    # API carries it, and the standalone page has the JS version.
    c=app.test_client()
    api=c.post('/api/simulate',json={'shape':'airfoil','speed_kmh':180,'angle':6}).get_json()
    assert api['speed_ratio_vs_stall']==1.58 and 'stall speed margin' in api['note'].lower()
    from pathlib import Path
    html=Path(__file__).with_name('wind_tunnel.html').read_text()
    assert 'function stallSpeedMargin(obj,angDeg,cl)' in html
    assert 'Stall speed margin:' in html and '__wtStallSpeedMargin' in html


def test_equivalent_flat_plate_area():
    import pytest
    from app import equivalent_flat_plate
    # f = drag / q = cd x reference area. Python airfoil at
    # 180 km/h and 6 degrees: cd 0.0315 on 0.60 m2 gives
    # 0.0189 m2, 189 cm2, a square about 13.7 cm a side.
    r=simulate('airfoil',180,6)
    assert r['flat_plate_area_m2']==0.0189
    assert r['flat_plate_area_cm2']==189
    assert r['flat_plate_square_side_cm']==13.7
    assert r['flat_plate_area_ft2']==0.203
    assert 'very slippery' in r['flat_plate_verdict']
    # Speed and altitude change drag and q together, so f stays
    # put. That is the honesty check on the readout.
    assert simulate('airfoil',90,6)['flat_plate_area_m2']==0.0189
    assert simulate('airfoil',180,6,altitude_m=5000)['flat_plate_area_m2']==0.0189
    # Scale grows reference area with scale squared, so f does too.
    assert simulate('airfoil',180,6,scale=2.0)['flat_plate_area_m2']==0.0756
    # Same speed, blunter and bigger shapes carry far more plate:
    # car 0.6996 m2 and box 0.3785 m2 against the airfoil 0.0189.
    assert simulate('car',180,6)['flat_plate_area_m2']==0.6996
    assert simulate('box',180,6)['flat_plate_area_m2']==0.3785
    assert simulate('sphere',180,0)['flat_plate_area_m2']==0.094
    # Direct call, zero q, and bad inputs.
    direct=equivalent_flat_plate(28.9,1531.3)
    assert direct['flat_plate_area_m2']==0.0189
    assert equivalent_flat_plate(10,0)['flat_plate_area_m2'] is None
    with pytest.raises(ValueError):
        equivalent_flat_plate(-1,100)
    with pytest.raises(ValueError):
        equivalent_flat_plate(10,float('nan'))
    # API carries it, and the standalone page has the JS version.
    c=app.test_client()
    api=c.post('/api/simulate',json={'shape':'airfoil','speed_kmh':180,'angle':6}).get_json()
    assert api['flat_plate_area_m2']==0.0189
    assert 'flat plate' in api['note'].lower()
    from pathlib import Path
    html=Path(__file__).with_name('wind_tunnel.html').read_text()
    assert 'function flatPlateArea(dragN,q)' in html
    assert 'Equivalent flat plate area:' in html and '__wtFlatPlate' in html


def test_center_of_pressure():
    import pytest
    from app import center_of_pressure
    # x_cp/c = 0.25 - cm_ac/cl with assumed cm_ac -0.10 for the
    # airfoil. At 6 degrees cl is 0.658, so the center of
    # pressure sits at 40.2 percent of chord, 15.2 points aft of
    # the quarter chord aerodynamic center.
    r=simulate('airfoil',180,6)
    assert r['center_of_pressure_pct_chord']==40.2
    assert r['aerodynamic_center_pct_chord']==25.0
    assert r['pitching_moment_coefficient_ac']==-0.10
    assert r['cp_aft_of_ac_pct_chord']==15.2
    assert 'aft of the quarter chord' in r['center_of_pressure_verdict']
    # It walks forward as angle and cl rise: 70.6 percent at
    # 2 degrees, 32.6 at 12, closing on the quarter chord.
    assert simulate('airfoil',180,2)['center_of_pressure_pct_chord']==70.6
    assert simulate('airfoil',180,12)['center_of_pressure_pct_chord']==32.6
    # Speed does not move it, only cl does.
    assert simulate('airfoil',60,6)['center_of_pressure_pct_chord']==40.2
    # At 1 degree lift is so small the formula puts it behind
    # the trailing edge, and the verdict says why instead of
    # pretending it is a point on the wing.
    low=simulate('airfoil',180,1)
    assert low['center_of_pressure_pct_chord']==116.2
    assert 'behind the trailing edge' in low['center_of_pressure_verdict']
    # Jet assumes cm_ac -0.05 and cl 0.64 at 8 degrees in the
    # Python model, so 32.8 percent of chord.
    jet=simulate('jet',500,8)
    assert jet['center_of_pressure_pct_chord']==32.8
    assert jet['pitching_moment_coefficient_ac']==-0.05
    # Past stall, zero lift, and non lifting shapes report none.
    stalled=simulate('airfoil',180,20)
    assert stalled['center_of_pressure_pct_chord'] is None
    assert 'stalled' in stalled['center_of_pressure_verdict']
    assert simulate('airfoil',180,0)['center_of_pressure_pct_chord'] is None
    for shape in ('sphere','cylinder','box','car'):
        out=simulate(shape,180,10)
        assert out['center_of_pressure_pct_chord'] is None
        assert out['aerodynamic_center_pct_chord'] is None
    with pytest.raises(ValueError):
        center_of_pressure('airfoil',6,float('nan'))
    # API carries it, and the standalone page has the JS version.
    c=app.test_client()
    api=c.post('/api/simulate',json={'shape':'airfoil','speed_kmh':180,'angle':6}).get_json()
    assert api['center_of_pressure_pct_chord']==40.2
    assert 'center of pressure' in api['note'].lower()
    from pathlib import Path
    html=Path(__file__).with_name('wind_tunnel.html').read_text()
    assert 'function centerOfPressure(obj,angDeg,cl)' in html
    assert 'Center of pressure:' in html and '__wtCenterOfPressure' in html


def test_gust_response():
    import pytest
    from app import gust_response
    # A 5 m/s upward gust tilts the relative wind by
    # atan(5 / speed). Airfoil at 180 km/h (50 m/s) and
    # 6 degrees: plus 5.71 degrees, delta cl 0.626 at the thin
    # airfoil slope, plus 575.4 N, a 95.2 percent lift jump,
    # leaving 3.3 degrees of stall margin.
    r=simulate('airfoil',180,6)
    assert r['gust_speed_ms']==5.0
    assert r['gust_delta_angle_deg']==5.71
    assert r['gust_delta_cl']==0.626
    assert r['gust_delta_lift_n']==575.4
    assert r['gust_delta_lift_pct']==95.2
    assert r['gust_angle_after_deg']==11.7
    assert r['gust_stall_margin_after_deg']==3.3
    assert 'big lift jump' in r['gust_verdict']
    # At 12 degrees the same gust stalls the wing with no pilot
    # input: 17.7 degrees, 2.7 past the 15 degree stall angle.
    near=simulate('airfoil',180,12)
    assert near['gust_angle_after_deg']==17.7
    assert near['gust_stall_margin_after_deg']==-2.7
    assert 'gust stalls the wing' in near['gust_verdict']
    # Double the speed halves the angle jump to 2.86 degrees
    # but the force jump doubles to 1153.6 N, because dynamic
    # pressure grows with speed squared.
    fast=simulate('airfoil',360,6)
    assert fast['gust_delta_angle_deg']==2.86
    assert fast['gust_delta_lift_n']==1153.6
    assert fast['gust_delta_lift_pct']==47.7
    # Jet at 500 km/h and 8 degrees in the Python model: slope
    # 0.08 per degree, so plus 2.06 degrees and 0.165 cl, about
    # 72.1 kN on the big reference area, 25.8 percent more lift.
    jet=simulate('jet',500,8)
    assert jet['gust_delta_angle_deg']==2.06
    assert jet['gust_delta_cl']==0.165
    assert jet['gust_delta_lift_n']==72105.8
    assert jet['gust_stall_margin_after_deg']==7.9
    # Past stall the slope is negative, so the gust adds angle
    # but not lift. Zero lift reports no percent. Non lifting
    # shapes report none instead of a fake gust load.
    stalled=simulate('airfoil',180,20)
    assert stalled['gust_delta_cl']==-0.343
    assert 'already stalled' in stalled['gust_verdict']
    assert simulate('airfoil',180,0)['gust_delta_lift_pct'] is None
    for shape in ('sphere','cylinder','box','car'):
        out=simulate(shape,180,10)
        assert out['gust_delta_angle_deg'] is None
        assert out['gust_delta_lift_n'] is None
    with pytest.raises(ValueError):
        gust_response('airfoil',6,0,1531.3,0.6,0.658)
    with pytest.raises(ValueError):
        gust_response('airfoil',6,50,float('nan'),0.6,0.658)
    # API carries it, and the standalone page has the JS version.
    c=app.test_client()
    api=c.post('/api/simulate',json={'shape':'airfoil','speed_kmh':180,'angle':6}).get_json()
    assert api['gust_delta_angle_deg']==5.71
    assert 'gust' in api['note'].lower()
    from pathlib import Path
    html=Path(__file__).with_name('wind_tunnel.html').read_text()
    assert 'function gustResponse(obj,angDeg,v,q,A,cl)' in html
    assert 'Vertical gust response:' in html and '__wtGust' in html

def test_compressibility_correction():
    import pytest
    from app import compressibility_correction
    # Prandtl-Glauert: factor 1 over sqrt(1 minus Mach squared).
    # Airfoil at 180 km/h is Mach 0.147, so the correction is
    # only 1.1 percent: cl 0.658 to 0.665, lift 604.5 to 611.1 N.
    r=simulate('airfoil',180,6)
    assert r['compressibility_factor']==1.011
    assert r['cl_compressibility_corrected']==0.665
    assert r['lift_compressibility_corrected_n']==611.1
    assert r['lift_compressibility_increase_pct']==1.1
    assert 'negligible' in r['compressibility_verdict']
    # Jet at 500 km/h and 8 degrees is Mach 0.408, factor 1.095,
    # so cl 0.64 really behaves like 0.701, 9.5 percent more lift
    # than the incompressible number.
    jet=simulate('jet',500,8)
    assert jet['mach']==0.408 and jet['compressibility_factor']==1.095
    assert jet['cl_compressibility_corrected']==0.701
    assert jet['lift_compressibility_increase_pct']==9.5
    # Same jet, same speed, at 10,000 m: colder air raises Mach
    # to 0.464 and the correction to 12.9 percent.
    high=simulate('jet',500,8,1,10000)
    assert high['mach']==0.464 and high['compressibility_factor']==1.129
    assert high['lift_compressibility_increase_pct']==12.9
    # At 800 km/h the factor is 1.32, a 32.0 percent lift bonus
    # the incompressible coefficients hide.
    fast=simulate('jet',800,8)
    assert fast['compressibility_factor']==1.32
    assert fast['lift_compressibility_increase_pct']==32.0
    assert 'strong compressibility' in fast['compressibility_verdict']
    # Past stall, and at Mach 0.8 and above (900 km/h at
    # altitude), no corrected lift is reported instead of a
    # factor the physics no longer supports.
    stalled=simulate('airfoil',180,20)
    assert stalled['compressibility_factor'] is None
    assert 'stalled' in stalled['compressibility_verdict']
    transonic=simulate('jet',900,8,1,10000)
    assert transonic['mach']>=0.8
    assert transonic['lift_compressibility_corrected_n'] is None
    assert 'transonic' in transonic['compressibility_verdict']
    # Non lifting shapes report none instead of a fake correction.
    for shape in ('sphere','cylinder','box','car'):
        out=simulate(shape,180,10)
        assert out['compressibility_factor'] is None
        assert out['cl_compressibility_corrected'] is None
    with pytest.raises(ValueError):
        compressibility_correction('airfoil',6,-0.1,0.658,604.5)
    with pytest.raises(ValueError):
        compressibility_correction('airfoil',6,float('nan'),0.658,604.5)
    # API carries it, and the standalone page has the JS version.
    c=app.test_client()
    api=c.post('/api/simulate',json={'shape':'jet','speed_kmh':500,'angle':8}).get_json()
    assert api['compressibility_factor']==1.095
    assert 'compressibility' in api['note'].lower()
    from pathlib import Path
    html=Path(__file__).with_name('wind_tunnel.html').read_text()
    assert 'function compressibilityCorrection(obj,angDeg,v,cl,lift)' in html
    assert 'Compressibility corrected lift:' in html
    assert '__wtCompressibility' in html

def test_boundary_layer_estimate():
    import pytest
    from app import boundary_layer
    # Flat plate correlations, characteristic length as run length,
    # transition assumed at Reynolds 500,000. Airfoil at 180 km/h:
    # Re 3,383,977 on a 1.0 m chord, turbulent, so thickness is
    # 0.37 / Re^0.2 = 18.3 mm, 1.83 percent of chord, and average
    # one side Cf is 0.074 / Re^0.2 = 0.00366.
    r=simulate('airfoil',180,6)
    assert r['reynolds']==3383977
    assert r['boundary_layer_thickness_mm']==18.3
    assert r['boundary_layer_pct_length']==1.83
    assert r['skin_friction_coefficient']==0.00366
    assert r['boundary_layer_regime']=='turbulent'
    assert r['boundary_layer_transition_reynolds']==500000
    assert r['boundary_layer_run_length_m']==1.0
    assert 'rough flat plate' in r['boundary_layer_estimate_quality']
    assert 'turbulent boundary layer' in r['boundary_layer_verdict']
    # Slow down to 18 km/h and Re falls to 338,397, below the
    # assumed transition: laminar, 5 / sqrt(Re) = 8.6 mm and
    # Cf 1.328 / sqrt(Re) = 0.00228, thinner and lower friction
    # but far more separation prone.
    slow=simulate('airfoil',18,6)
    assert slow['boundary_layer_regime']=='laminar'
    assert slow['boundary_layer_thickness_mm']==8.6
    assert slow['boundary_layer_pct_length']==0.86
    assert slow['skin_friction_coefficient']==0.00228
    assert 'separates easily' in slow['boundary_layer_verdict']
    # The simple switch at transition is abrupt and the verdict
    # says so: just below 500,000 the laminar formulas give
    # 7.1 mm and Cf 0.00188, at 500,000 the turbulent formulas
    # jump to 26.8 mm and Cf 0.00536 because they assume
    # turbulence from the front. Real transition is gradual.
    below=boundary_layer('airfoil',6,499999,1.0)
    assert below['boundary_layer_regime']=='laminar'
    assert below['boundary_layer_thickness_mm']==7.1
    assert below['skin_friction_coefficient']==0.00188
    at=boundary_layer('airfoil',6,500000,1.0)
    assert at['boundary_layer_regime']=='turbulent'
    assert at['boundary_layer_thickness_mm']==26.8
    assert at['boundary_layer_pct_length']==2.68
    assert at['skin_friction_coefficient']==0.00536
    assert 'overestimates' in at['boundary_layer_verdict']
    # Jet at 500 km/h runs 17.0 m in the Python model, so Re is
    # about 160 million and the layer is 143.9 mm thick at the
    # rear yet only 0.85 percent of length, Cf 0.00169. The car
    # at 180 km/h on 4.5 m reads 60.9 mm, 1.35 percent, Cf
    # 0.00271. Longer run, thicker layer in mm, thinner as a
    # percent, lower Cf.
    jet=simulate('jet',500,8)
    assert jet['boundary_layer_run_length_m']==17.0
    assert jet['boundary_layer_thickness_mm']==143.9
    assert jet['boundary_layer_pct_length']==0.85
    assert jet['skin_friction_coefficient']==0.00169
    assert 'thin turbulent' in jet['boundary_layer_verdict']
    car=simulate('car',180,0)
    assert car['boundary_layer_thickness_mm']==60.9
    assert car['boundary_layer_pct_length']==1.35
    assert car['skin_friction_coefficient']==0.00271
    # Bluff shapes still get numbers, but labelled crude order of
    # magnitude only, because separation dominates their drag.
    sphere=simulate('sphere',180,0)
    assert sphere['boundary_layer_thickness_mm']==10.5
    assert sphere['boundary_layer_pct_length']==2.1
    assert sphere['skin_friction_coefficient']==0.0042
    assert 'crude' in sphere['boundary_layer_estimate_quality']
    for shape in ('cylinder','box'):
        out=simulate(shape,180,0)
        assert out['boundary_layer_thickness_mm'] is not None
        assert 'crude' in out['boundary_layer_estimate_quality']
    # Altitude thins the air, lowers Re, and thickens the layer:
    # same airfoil at 10,000 m reads 23.1 mm and Cf 0.00463.
    high=simulate('airfoil',180,6,1,10000)
    assert high['boundary_layer_thickness_mm']==23.1
    assert high['skin_friction_coefficient']==0.00463
    # Scale doubles run length, so mm thickness grows but the
    # percent of length and Cf fall.
    big=simulate('airfoil',180,6,scale=2.0)
    assert big['boundary_layer_run_length_m']==2.0
    assert big['boundary_layer_thickness_mm']==31.9
    assert big['boundary_layer_pct_length']==1.59
    assert big['skin_friction_coefficient']==0.00319
    # Past stall the flow is separated, so no attached estimate.
    stalled=simulate('airfoil',180,20)
    assert stalled['boundary_layer_thickness_mm'] is None
    assert stalled['skin_friction_coefficient'] is None
    assert 'stalled' in stalled['boundary_layer_verdict']
    # Zero Reynolds or zero length reports none, bad input raises.
    assert boundary_layer('airfoil',6,0,1.0)['boundary_layer_thickness_mm'] is None
    assert boundary_layer('airfoil',6,1000000,0)['skin_friction_coefficient'] is None
    with pytest.raises(ValueError):
        boundary_layer('airfoil',6,float('nan'),1.0)
    with pytest.raises(ValueError):
        boundary_layer('airfoil',6,-1,1.0)
    with pytest.raises(ValueError):
        boundary_layer('banana',6,1000000,1.0)
    # API carries it, and the standalone page has the JS version.
    c=app.test_client()
    api=c.post('/api/simulate',json={'shape':'airfoil','speed_kmh':180,'angle':6}).get_json()
    assert api['boundary_layer_thickness_mm']==18.3
    assert 'boundary layer' in api['note'].lower()
    from pathlib import Path
    html=Path(__file__).with_name('wind_tunnel.html').read_text()
    assert 'function boundaryLayer(obj,angDeg,Re,L)' in html
    assert 'Boundary layer estimate:' in html
    assert '__wtBoundaryLayer' in html
