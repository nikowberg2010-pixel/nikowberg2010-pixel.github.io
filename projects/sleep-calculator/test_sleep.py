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

def test_analyze_log_debt_and_consistency():
    from app import analyze_log
    rows=[{'date':f'2026-12-{d:02d}','hours':h,'rested':3}
          for d,h in zip(range(1,8),[8,8,9,7,8,9,7])]
    result=analyze_log(rows,target_hours=9)
    assert result['nights']==7 and result['average_hours']==8.0
    assert result['sleep_debt_hours']==7.0
    assert result['nights_meeting_target']==2 and result['percent_meeting_target']==29
    assert result['shortest_hours']==7 and result['longest_hours']==9
    assert result['consistency']=='Fairly steady'
    assert result['suggested_extra_per_night']==1.0  # capped, not 7/3 hours

def test_analyze_log_surplus_dedupe_and_empty():
    from app import analyze_log
    rows=[{'date':'2026-12-01','hours':7},{'date':'2026-12-01','hours':9.5},
          {'date':'2026-12-02','hours':9.5}]
    result=analyze_log(rows,target_hours=9)
    assert result['nights']==2 and result['sleep_debt_hours']==-1.0
    assert result['suggested_extra_per_night']==0
    assert analyze_log([],target_hours=9)['nights']==0
    import pytest
    with pytest.raises(ValueError):
        analyze_log([{'date':'2026-12-01','hours':30}],target_hours=9)
