from app import calculate
def test_wake_630_recommends_915_for_teen():
    result=calculate({'mode':'wake','wake_time':'06:30','age':16,'latency':15})
    assert result['recommended']['bedtime']=='9:15 PM'
    assert result['recommended']['sleep_hours']==9

def test_degenerate_inputs_rejected():
    import pytest
    with pytest.raises(ValueError):
        calculate({'mode':'wake','wake_time':'06:30','age':16,'latency':-600})
    with pytest.raises(ValueError):
        calculate({'mode':'banana','bedtime':'22:30','age':16,'latency':15})
