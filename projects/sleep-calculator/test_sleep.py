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

def test_analyze_log_rested_pattern():
    from app import analyze_log
    rows=[{'date':'2026-12-01','hours':9,'rested':5},
          {'date':'2026-12-02','hours':9.5,'rested':4},
          {'date':'2026-12-03','hours':8.5,'rested':4},
          {'date':'2026-12-04','hours':7,'rested':2},
          {'date':'2026-12-05','hours':6.5,'rested':1},
          {'date':'2026-12-06','hours':8,'rested':3}]
    rested=analyze_log(rows,target_hours=9)['rested']
    assert rested['rated_nights']==6
    assert rested['nights_rested_well']==3 and rested['nights_rested_poorly']==2
    assert rested['avg_hours_rested_well']==9.0
    assert rested['avg_hours_rested_poorly']==6.75
    assert rested['hours_difference']==2.25
    assert 'not proof' in rested['note']

def test_analyze_log_rested_too_few_and_invalid():
    from app import analyze_log
    few=analyze_log([{'date':'2026-12-01','hours':9,'rested':5},
                     {'date':'2026-12-02','hours':7,'rested':1}],target_hours=9)['rested']
    assert few['rated_nights']==2 and 'at least 5' in few['note']
    assert analyze_log([],target_hours=9)['rested']['rated_nights']==0
    import pytest
    with pytest.raises(ValueError):
        analyze_log([{'date':'2026-12-01','hours':9,'rested':9}],target_hours=9)

def test_weekday_weekend_gap():
    from app import analyze_log
    # 2026-12-21 is a Monday. Weekday nights 7h, Fri and Sat nights 10h.
    rows=[{'date':f'2026-12-{d}','hours':h} for d,h in
          [(21,7),(22,7),(23,7),(24,7),(25,10),(26,10)]]
    out=analyze_log(rows,target_hours=9,window=7)['weekday_weekend']
    assert out['avg_weekday_hours']==7 and out['avg_weekend_hours']==10
    assert out['weekend_minus_weekday_hours']==3
    assert 'paying the debt' in out['note']
    few=analyze_log(rows[:2],target_hours=9)['weekday_weekend']
    assert few['weekend_minus_weekday_hours'] is None
