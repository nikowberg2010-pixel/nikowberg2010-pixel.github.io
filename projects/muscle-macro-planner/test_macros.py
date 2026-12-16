from app import plan
def test_160_to_175_plan_is_sensible():
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,'height_in':70,
                 'activity':'athlete','gain_rate_lb_week':0.35,'meals':4})
    assert 2800 <= result['calories'] <= 3600
    assert 130 <= result['protein_g'] <= 175
    assert result['weeks_to_target'] > 40
