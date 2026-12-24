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

def test_social_jetlag_weekend_midpoint_shift():
    from app import analyze_log
    # 2026-12-21 is a Monday. Weekday nights 10 PM to 6 AM (midpoint
    # 2 AM), Friday and Saturday nights midnight to 9 AM (midpoint
    # 4:30 AM), so the weekend clock shifts 2.5 hours later.
    rows=[{'date':f'2026-12-{d}','hours':8,'bedtime':'22:00','wake_time':'06:00'}
          for d in (21,22,23,24)]
    rows+=[{'date':f'2026-12-{d}','hours':9,'bedtime':'00:00','wake_time':'09:00'}
           for d in (25,26)]
    sj=analyze_log(rows,target_hours=9,window=7)['social_jetlag']
    assert sj['weekday_midpoint']=='2:00 AM'
    assert sj['weekend_midpoint']=='4:30 AM'
    assert sj['social_jetlag_hours']==2.5
    assert 'social jetlag' in sj['note']

def test_social_jetlag_midnight_wrap_and_missing_times():
    from app import analyze_log
    # Bedtimes either side of midnight must average near midnight,
    # not near noon. Weekday midpoints about 3 AM, weekend about 3 AM.
    rows=[{'date':'2026-12-21','hours':8,'bedtime':'23:50','wake_time':'06:10'},
          {'date':'2026-12-22','hours':8,'bedtime':'00:10','wake_time':'06:30'},
          {'date':'2026-12-25','hours':8,'bedtime':'23:00','wake_time':'07:00'},
          {'date':'2026-12-26','hours':8,'bedtime':'23:00','wake_time':'07:00'},
          {'date':'2026-12-27','hours':8}]  # no times, skipped and counted
    sj=analyze_log(rows,target_hours=9,window=7)['social_jetlag']
    assert abs(sj['social_jetlag_hours'])<0.5
    assert sj['nights_without_times']==1
    few=analyze_log(rows[:2],target_hours=9)['social_jetlag']
    assert few['social_jetlag_hours'] is None
    assert analyze_log([],target_hours=9)['social_jetlag']['social_jetlag_hours'] is None
    import pytest
    with pytest.raises(ValueError):
        analyze_log([{'date':'2026-12-21','hours':8,'bedtime':'23:00'}],target_hours=9)
    with pytest.raises(ValueError):
        analyze_log([{'date':'2026-12-21','hours':8,'bedtime':'25:00','wake_time':'06:00'}],target_hours=9)

def test_wake_regularity_steady_and_irregular():
    from app import analyze_log
    rows=[{'date':f'2026-12-{d}','hours':8,'bedtime':'22:00','wake_time':w}
          for d,w in [(21,'06:00'),(22,'06:10'),(23,'05:50'),(24,'06:00')]]
    wr=analyze_log(rows,target_hours=9)['wake_regularity']
    assert wr['timed_nights']==4 and wr['typical_wake_time']=='6:00 AM'
    assert wr['stdev_minutes']==7.1  # deviations 0, 10, -10, 0 minutes
    assert wr['spread_minutes']==20
    assert wr['earliest_wake_time']=='5:50 AM'
    assert wr['latest_wake_time']=='6:10 AM'
    assert wr['verdict']=='Very regular'
    wild=[{'date':f'2026-12-{d}','hours':8,'bedtime':'22:00','wake_time':w}
          for d,w in [(21,'05:00'),(22,'07:00'),(23,'09:00')]]
    wr=analyze_log(wild,target_hours=9)['wake_regularity']
    assert wr['stdev_minutes']==98.0 and wr['spread_minutes']==240
    assert wr['verdict']=='Very irregular'

def test_wake_regularity_midnight_wrap_and_too_few():
    from app import analyze_log
    # Wake times either side of midnight are 20 minutes apart, not
    # almost a day apart. A plain average would land near noon.
    rows=[{'date':f'2026-12-{d}','hours':8,'bedtime':'16:00','wake_time':w}
          for d,w in [(21,'23:50'),(22,'00:10'),(23,'00:00')]]
    wr=analyze_log(rows,target_hours=9)['wake_regularity']
    assert wr['typical_wake_time']=='12:00 AM'
    assert wr['stdev_minutes']==8.2 and wr['spread_minutes']==20
    assert wr['earliest_wake_time']=='11:50 PM'
    assert wr['latest_wake_time']=='12:10 AM'
    assert wr['verdict']=='Very regular'
    few=analyze_log(rows[:2]+[{'date':'2026-12-24','hours':8}],
                    target_hours=9)['wake_regularity']
    assert few['timed_nights']==2 and few['nights_without_times']==1
    assert few['stdev_minutes'] is None and few['verdict'] is None
    assert analyze_log([],target_hours=9)['wake_regularity']['timed_nights']==0

def test_nap_window_from_wake_time():
    # Default teen plan: wake 6:30 AM, recommended bedtime 9:15 PM.
    # The nap window opens 6 hours after waking (12:30 PM) and a nap
    # should end at least 6 hours before bedtime (3:15 PM), so a short
    # nap can start by 2:55 PM and a full cycle nap by 1:45 PM.
    result=calculate({'mode':'wake','wake_time':'06:30','age':16,'latency':15})
    nap=result['nap_window']
    assert nap['suggested_start']=='12:30 PM'
    assert nap['latest_end']=='3:15 PM'
    assert [(o['minutes'],o['start_by'],o['fits_window']) for o in nap['options']]==[
        (20,'2:55 PM',True),(90,'1:45 PM',True)]
    assert 'not medical advice' in nap['note']

def test_nap_window_bedtime_mode_and_adult():
    # Bedtime mode anchors to the recommended wake time instead.
    # Bed 10:30 PM, teen recommendation wakes 7:45 AM, so the window
    # opens 1:45 PM and ends by 4:30 PM.
    result=calculate({'mode':'bed','bedtime':'22:30','age':16,'latency':15})
    assert result['recommended']['wake_time']=='7:45 AM'
    assert result['nap_window']['suggested_start']=='1:45 PM'
    assert result['nap_window']['latest_end']=='4:30 PM'
    # Adult recommendation is one cycle shorter, so the awake stretch is
    # longer and the window closes later relative to bedtime.
    adult=calculate({'mode':'wake','wake_time':'07:00','age':30,'latency':15})
    assert adult['recommended']['bedtime']=='11:15 PM'
    assert adult['nap_window']['suggested_start']=='1:00 PM'
    assert adult['nap_window']['latest_end']=='5:15 PM'
    assert all(o['fits_window'] for o in adult['nap_window']['options'])

def test_sleep_efficiency_from_time_in_bed():
    from app import analyze_log
    # 11 PM to 7 AM is 8 hours in bed, 7.2 asleep is 90 percent, with
    # about 48 minutes awake in bed.
    rows=[{'date':f'2026-12-{d:02d}','hours':7.2,'rested':4,
           'bedtime':'23:00','wake_time':'07:00'} for d in (14,15,16)]
    eff=analyze_log(rows)['sleep_efficiency']
    assert eff['timed_nights']==3 and eff['inconsistent_nights']==0
    assert eff['efficiency_percent']==90.0
    assert eff['avg_time_in_bed_hours']==8.0 and eff['avg_hours_asleep']==7.2
    assert eff['avg_awake_in_bed_minutes']==48
    assert '85 percent' in eff['verdict']
    # Weighted by totals: 6 of 8 hours plus 9 of 10 plus 7.2 of 8 is
    # 22.2 of 26 hours, about 85.4 percent, not the plain mean of
    # 75, 90 and 90.
    mixed=analyze_log([
        {'date':'2026-12-14','hours':6,'bedtime':'23:00','wake_time':'07:00'},
        {'date':'2026-12-15','hours':9,'bedtime':'22:00','wake_time':'08:00'},
        {'date':'2026-12-16','hours':7.2,'bedtime':'23:00','wake_time':'07:00'},
    ])['sleep_efficiency']
    assert mixed['efficiency_percent']==85.4

def test_sleep_efficiency_inconsistent_and_too_few():
    from app import analyze_log
    # Hours asleep cannot exceed time in bed. That row is excluded and
    # counted, and with only two usable nights there is no verdict yet.
    rows=[{'date':'2026-12-14','hours':7.2,'bedtime':'23:00','wake_time':'07:00'},
          {'date':'2026-12-15','hours':7.2,'bedtime':'23:00','wake_time':'07:00'},
          {'date':'2026-12-16','hours':9.5,'bedtime':'23:00','wake_time':'07:00'},
          {'date':'2026-12-17','hours':8}]
    eff=analyze_log(rows)['sleep_efficiency']
    assert eff['timed_nights']==2 and eff['inconsistent_nights']==1
    assert eff['nights_without_times']==1
    assert eff['efficiency_percent'] is None and eff['verdict'] is None
    # Low efficiency gets the plain below the mark verdict.
    low=analyze_log([{'date':f'2026-12-{d:02d}','hours':6.4,
                      'bedtime':'22:00','wake_time':'06:00'}
                     for d in (14,15,16)])['sleep_efficiency']
    assert low['efficiency_percent']==80.0
    assert low['verdict'].startswith('Below')
    assert analyze_log([])['sleep_efficiency']['efficiency_percent'] is None

def test_sleep_timing_drift_later_and_steady():
    from app import analyze_log
    # Bed and wake both slide 10 minutes later each night for a week,
    # so the midpoint drifts exactly 10 minutes a day, 60 over the span.
    rows=[]
    for i in range(7):
        bed=22*60+30+10*i; wake=6*60+30+10*i
        rows.append({'date':f'2026-12-{14+i:02d}','hours':8,
                     'bedtime':f'{bed//60%24:02d}:{bed%60:02d}',
                     'wake_time':f'{wake//60:02d}:{wake%60:02d}'})
    drift=analyze_log(rows)['sleep_timing_drift']
    assert drift['drift_minutes_per_day']==10.0
    assert drift['span_days']==6 and drift['total_shift_minutes']==60
    assert drift['latest_midpoint']=='3:30 AM'
    assert drift['projected_midpoint_in_7_days']=='4:40 AM'
    assert drift['verdict']=='Drifting later'
    assert 'not a medical measure' in drift['note']
    steady=analyze_log([{'date':f'2026-12-{14+i:02d}','hours':8,
                         'bedtime':'23:00','wake_time':'07:00'}
                        for i in range(5)])['sleep_timing_drift']
    assert steady['drift_minutes_per_day']==0.0
    assert steady['verdict']=='Holding steady'
    assert steady['projected_midpoint_in_7_days']=='3:00 AM'

def test_sleep_timing_drift_midnight_and_too_few():
    from app import analyze_log
    # Midpoints cross midnight (11:50 PM to 12:20 AM). Unwrapping must
    # read that as 10 minutes later a day, not a jump of almost a day.
    rows=[{'date':f'2026-12-{14+i:02d}','hours':4,'bedtime':b,'wake_time':w}
          for i,(b,w) in enumerate([('21:50','01:50'),('22:00','02:00'),
                                    ('22:10','02:10'),('22:20','02:20')])]
    drift=analyze_log(rows)['sleep_timing_drift']
    assert drift['drift_minutes_per_day']==10.0
    assert drift['latest_midpoint']=='12:20 AM'
    assert drift['projected_midpoint_in_7_days']=='1:30 AM'
    # Earlier drift gets the earlier verdict, and too few timed nights
    # (including untimed rows) gives no verdict at all.
    earlier=analyze_log([{'date':f'2026-12-{14+i:02d}','hours':8,
                          'bedtime':f'23:{30-10*i:02d}','wake_time':f'07:{30-10*i:02d}'}
                         for i in range(4)])['sleep_timing_drift']
    assert earlier['drift_minutes_per_day']==-10.0
    assert earlier['verdict']=='Drifting earlier'
    few=analyze_log(rows[:3]+[{'date':'2026-12-20','hours':8}])['sleep_timing_drift']
    assert few['timed_nights']==3 and few['nights_without_times']==1
    assert few['drift_minutes_per_day'] is None and few['verdict'] is None
    assert analyze_log([])['sleep_timing_drift']['verdict'] is None

def test_bedtime_regularity_steady_and_irregular():
    from app import analyze_log
    # Bedtimes within 20 minutes of each other around 10:30 PM.
    rows=[{'date':f'2026-12-{14+i:02d}','hours':8,'bedtime':b,'wake_time':'06:30'}
          for i,b in enumerate(['22:30','22:40','22:20','22:35','22:25'])]
    reg=analyze_log(rows)['bedtime_regularity']
    assert reg['typical_bedtime']=='10:30 PM'
    assert reg['stdev_minutes']==7.1 and reg['spread_minutes']==20
    assert reg['earliest_bedtime']=='10:20 PM'
    assert reg['latest_bedtime']=='10:40 PM'
    assert reg['verdict']=='Very regular'
    assert 'not a medical measure' in reg['note']
    # Bedtimes scattered over 3 hours read as very irregular, even
    # though the wake time never moves.
    scattered=[{'date':f'2026-12-{14+i:02d}','hours':7,'bedtime':b,
                'wake_time':'07:00'}
               for i,b in enumerate(['22:00','23:30','21:30','00:30','22:15'])]
    reg=analyze_log(scattered)['bedtime_regularity']
    assert reg['typical_bedtime']=='10:45 PM'
    assert reg['stdev_minutes']==65.7 and reg['spread_minutes']==180
    assert reg['earliest_bedtime']=='9:30 PM'
    assert reg['latest_bedtime']=='12:30 AM'
    assert reg['verdict']=='Very irregular'

def test_bedtime_regularity_midnight_and_too_few():
    from app import analyze_log
    # Bedtimes either side of midnight are 20 minutes apart, not
    # almost a day apart, and the typical bedtime lands at midnight.
    rows=[{'date':f'2026-12-{14+i:02d}','hours':7,'bedtime':b,'wake_time':'07:00'}
          for i,b in enumerate(['23:50','00:10','23:55','00:05'])]
    reg=analyze_log(rows)['bedtime_regularity']
    assert reg['typical_bedtime']=='12:00 AM'
    assert reg['spread_minutes']==20 and reg['verdict']=='Very regular'
    assert reg['earliest_bedtime']=='11:50 PM'
    assert reg['latest_bedtime']=='12:10 AM'
    # Too few timed nights gives no verdict, and untimed rows count.
    few=analyze_log(rows[:2]+[{'date':'2026-12-20','hours':8}])['bedtime_regularity']
    assert few['timed_nights']==2 and few['nights_without_times']==1
    assert few['typical_bedtime'] is None and few['verdict'] is None
    assert analyze_log([])['bedtime_regularity']['verdict'] is None

def test_core_sleep_window_shared_stretch():
    from app import analyze_log
    # Windows 10:30 PM to 6:30 AM, 11 PM to 7 AM and 10:45 PM to
    # 6:15 AM share 11 PM to 6:15 AM, which is 435 minutes and
    # 92.6 percent of the average 7.83 hour window.
    rows=[{'date':f'2026-12-{14+i:02d}','hours':8,'bedtime':b,'wake_time':w}
          for i,(b,w) in enumerate([('22:30','06:30'),('23:00','07:00'),
                                    ('22:45','06:15')])]
    core=analyze_log(rows)['core_sleep_window']
    assert core['core_start']=='11:00 PM' and core['core_end']=='6:15 AM'
    assert core['core_minutes']==435 and core['core_hours']==7.25
    assert core['average_window_hours']==7.83
    assert core['percent_of_average']==92.6
    assert core['verdict']=='Very consistent window'
    assert 'not a medical measure' in core['note']

def test_core_sleep_window_midnight_no_overlap_and_too_few():
    from app import analyze_log
    # Bedtimes either side of midnight still intersect correctly:
    # the latest bedtime is 12:10 AM and the earliest wake is
    # 6:55 AM, a 405 minute core that crosses no wrap error.
    rows=[{'date':f'2026-12-{14+i:02d}','hours':7,'bedtime':b,'wake_time':w}
          for i,(b,w) in enumerate([('23:50','07:00'),('00:10','07:10'),
                                    ('23:55','06:55')])]
    core=analyze_log(rows)['core_sleep_window']
    assert core['core_start']=='12:10 AM' and core['core_end']=='6:55 AM'
    assert core['core_minutes']==405 and core['core_hours']==6.75
    # Windows that never overlap give a zero core, not a negative one.
    disjoint=[{'date':f'2026-12-{14+i:02d}','hours':3,'bedtime':b,'wake_time':w}
              for i,(b,w) in enumerate([('20:00','23:00'),('01:00','09:00'),
                                        ('22:00','06:00')])]
    core=analyze_log(disjoint)['core_sleep_window']
    assert core['core_minutes']==0 and core['core_start'] is None
    assert core['verdict']=='No shared core window'
    # Too few timed nights gives no verdict, and untimed rows count.
    few=analyze_log(rows[:2]+[{'date':'2026-12-20','hours':8}])['core_sleep_window']
    assert few['timed_nights']==2 and few['nights_without_times']==1
    assert few['core_minutes'] is None and few['verdict'] is None
    assert analyze_log([])['core_sleep_window']['verdict'] is None

def test_duration_distribution_median_quartiles_and_bands():
    from app import analyze_log
    # Sorted hours are 5.5, 6, 6.5, 7, 8, 9, 10. The median is 7,
    # quartiles by linear interpolation are 6.25 and 8.5, and nights
    # exactly on 6 and 9 hours count in the higher band.
    rows=[{'date':f'2026-12-{14+i:02d}','hours':h}
          for i,h in enumerate([7,5.5,9,6,10,8,6.5])]
    dist=analyze_log(rows,target_hours=9)['duration_distribution']
    assert dist['nights']==7 and dist['median_hours']==7
    assert dist['q1_hours']==6.25 and dist['q3_hours']==8.5
    assert dist['iqr_hours']==2.25
    assert [(b['label'],b['nights'],b['percent']) for b in dist['bands']]==[
        ('Under 6 hours',1,14.3),('6 to under 7 hours',2,28.6),
        ('7 to under 8 hours',1,14.3),('8 to under 9 hours',1,14.3),
        ('9 hours or more',2,28.6)]
    assert dist['verdict']=='Typical night is more than an hour under the target'
    assert 'not a medical measure' in dist['note']

def test_duration_distribution_verdict_and_too_few():
    from app import analyze_log
    # Five nights from 6 to 10 hours: median 8, quartiles 7 and 9,
    # so the typical night sits within an hour of a 9 hour target.
    rows=[{'date':f'2026-12-{14+i:02d}','hours':h}
          for i,h in enumerate([6,7,8,9,10])]
    dist=analyze_log(rows,target_hours=9)['duration_distribution']
    assert dist['median_hours']==8 and dist['iqr_hours']==2
    assert dist['verdict']=='Typical night is within an hour of the target'
    # Four nights is below the threshold, so no quartiles or verdict.
    few=analyze_log(rows[:4],target_hours=9)['duration_distribution']
    assert few['nights']==4 and few['median_hours'] is None
    assert few['bands']==[] and few['verdict'] is None
    assert 'at least 5 nights' in few['note']
    assert analyze_log([],target_hours=9)['duration_distribution']['nights']==0

def test_social_jetlag_shift_breakdown_bedtime_vs_wake():
    from app import analyze_log
    # Weekday nights 10 PM to 6 AM, weekend nights midnight to
    # 9 AM. Bedtime moves 120 minutes later and wake time 180
    # minutes later, so each contributes half of itself, 60 and
    # 90 minutes, to the 150 minute midpoint shift, and time in
    # bed grows by the 60 minute gap between the two shifts.
    rows=[{'date':f'2026-12-{d}','hours':8,'bedtime':'22:00','wake_time':'06:00'}
          for d in (21,22,23,24)]
    rows+=[{'date':f'2026-12-{d}','hours':9,'bedtime':'00:00','wake_time':'09:00'}
           for d in (25,26)]
    sj=analyze_log(rows,target_hours=9,window=7)['social_jetlag']
    assert sj['midpoint_shift_minutes']==150.0
    assert sj['weekday_bedtime']=='10:00 PM' and sj['weekend_bedtime']=='12:00 AM'
    assert sj['weekday_wake_time']=='6:00 AM' and sj['weekend_wake_time']=='9:00 AM'
    assert sj['bedtime_shift_minutes']==120.0 and sj['wake_shift_minutes']==180.0
    assert sj['bedtime_contribution_minutes']==60.0
    assert sj['wake_contribution_minutes']==90.0
    assert (sj['bedtime_contribution_minutes']
            +sj['wake_contribution_minutes'])==sj['midpoint_shift_minutes']
    assert sj['weekday_time_in_bed_hours']==8.0
    assert sj['weekend_time_in_bed_hours']==9.0
    assert sj['time_in_bed_difference_minutes']==60.0
    assert sj['shift_driver']=='Bedtime and wake time both move later together'
    assert 'not proven time asleep' in sj['driver_note']
    assert 'not a medical measure' in sj['driver_note']
    # Only bedtime moves: midnight instead of 10 PM, same 6 AM
    # wake time, so the whole 60 minute midpoint shift comes from
    # bedtime and time in bed shrinks by 2 hours.
    bed_only=[{'date':f'2026-12-{d}','hours':8,'bedtime':'22:00','wake_time':'06:00'}
              for d in (21,22)]
    bed_only+=[{'date':f'2026-12-{d}','hours':6,'bedtime':'00:00','wake_time':'06:00'}
               for d in (25,26)]
    sj=analyze_log(bed_only,target_hours=9,window=7)['social_jetlag']
    assert sj['bedtime_shift_minutes']==120.0 and sj['wake_shift_minutes']==0.0
    assert sj['midpoint_shift_minutes']==60.0
    assert sj['time_in_bed_difference_minutes']==-120.0
    assert sj['shift_driver']=='Mostly the later weekend bedtime'

def test_social_jetlag_breakdown_midnight_wrap_and_too_few():
    from app import analyze_log
    # Weekday bedtimes straddle midnight, 11:50 PM and 12:10 AM,
    # averaging near midnight on the circle, not near noon.
    # Weekend bedtime is an hour earlier and wake time 40 minutes
    # later, so the halves pull in opposite directions and the
    # midpoint barely moves while time in bed grows.
    rows=[{'date':'2026-12-21','hours':6.33,'bedtime':'23:50','wake_time':'06:10'},
          {'date':'2026-12-22','hours':6.33,'bedtime':'00:10','wake_time':'06:30'},
          {'date':'2026-12-25','hours':8,'bedtime':'23:00','wake_time':'07:00'},
          {'date':'2026-12-26','hours':8,'bedtime':'23:00','wake_time':'07:00'}]
    sj=analyze_log(rows,target_hours=9,window=7)['social_jetlag']
    assert sj['weekday_bedtime']=='12:00 AM' and sj['weekend_bedtime']=='11:00 PM'
    assert sj['bedtime_shift_minutes']==-60.0 and sj['wake_shift_minutes']==40.0
    assert sj['midpoint_shift_minutes']==-10.0
    assert sj['shift_driver']=='Bedtime and wake time pull in opposite directions'
    assert sj['time_in_bed_difference_minutes']==100.0
    # An earlier weekend clock reads as negative shifts throughout.
    earlier=[{'date':f'2026-12-{d}','hours':8,'bedtime':'23:00','wake_time':'07:00'}
             for d in (21,22)]
    earlier+=[{'date':f'2026-12-{d}','hours':8,'bedtime':'22:00','wake_time':'06:00'}
              for d in (25,26)]
    sj=analyze_log(earlier,target_hours=9,window=7)['social_jetlag']
    assert sj['midpoint_shift_minutes']==-60.0
    assert sj['shift_driver']=='Bedtime and wake time both move earlier together'
    assert sj['time_in_bed_difference_minutes']==0.0
    # Too few timed nights: every breakdown field stays None.
    few=analyze_log(rows[:1],target_hours=9)['social_jetlag']
    assert few['bedtime_shift_minutes'] is None and few['shift_driver'] is None
    assert analyze_log([],target_hours=9)['social_jetlag']['driver_note'] is None

def test_target_streaks_blocks_and_current_run():
    from app import analyze_log
    # Two full nights, three short nights in a block, then two full
    # nights. The latest streak is the second meeting run, and the
    # longest meeting tie keeps the earliest run.
    rows=[{'date':f'2026-12-{14+i:02d}','hours':h}
          for i,h in enumerate([9,9.5,7,7,7,9,9])]
    streaks=analyze_log(rows,target_hours=9)['target_streaks']
    assert streaks['longest_meeting_streak']==2
    assert streaks['longest_meeting_start']=='2026-12-14'
    assert streaks['longest_meeting_end']=='2026-12-15'
    assert streaks['longest_under_streak']==3
    assert streaks['longest_under_start']=='2026-12-16'
    assert streaks['longest_under_end']=='2026-12-18'
    assert streaks['current_streak_type']=='meeting'
    assert streaks['current_streak_nights']==2
    assert streaks['current_streak_start']=='2026-12-19'
    assert streaks['verdict']=='Short nights come in a block'
    assert 'not a medical measure' in streaks['note']

def test_target_streaks_gap_breaks_run_and_too_few():
    from app import analyze_log
    # Dec 16 is missing, so the three full nights are a run of two
    # plus a single, not a run of three. The log ends under target.
    rows=[{'date':d,'hours':h} for d,h in
          [('2026-12-14',9),('2026-12-15',9),('2026-12-17',9),
           ('2026-12-18',7),('2026-12-19',7)]]
    streaks=analyze_log(rows,target_hours=9)['target_streaks']
    assert streaks['longest_meeting_streak']==2
    assert streaks['longest_under_streak']==2
    assert streaks['current_streak_type']=='under'
    assert streaks['current_streak_nights']==2
    assert streaks['current_streak_start']=='2026-12-18'
    # A night exactly on target counts as meeting it.
    exact=analyze_log([{'date':f'2026-12-{14+i:02d}','hours':9}
                       for i in range(3)],target_hours=9)['target_streaks']
    assert exact['longest_meeting_streak']==3
    assert exact['longest_under_streak']==0
    assert exact['longest_under_start'] is None
    few=analyze_log(rows[:2],target_hours=9)['target_streaks']
    assert few['longest_meeting_streak'] is None and few['verdict'] is None
    assert analyze_log([],target_hours=9)['target_streaks']['nights']==0

def test_recovery_pattern_longer_nights_after_short_nights():
    from app import analyze_log
    # Short 7 hour nights are each followed by 10 hours. Nights
    # meeting the target are followed by 9, 7, 9 and 9 hours.
    rows=[{'date':f'2026-12-{14+i:02d}','hours':h}
          for i,h in enumerate([7,10,9,7,10,9,9])]
    recovery=analyze_log(rows,target_hours=9)['recovery_pattern']
    assert recovery['consecutive_pairs']==6
    assert recovery['pairs_skipped_for_missing_dates']==0
    assert recovery['after_under']=={'pairs':2,'avg_previous_hours':7.0,
        'avg_next_hours':10.0,'avg_change_hours':3.0,
        'next_meeting_percent':100.0}
    assert recovery['after_meeting']['pairs']==4
    assert recovery['after_meeting']['avg_next_hours']==8.5
    assert recovery['after_meeting']['avg_change_hours']==-1.0
    assert recovery['after_meeting']['next_meeting_percent']==75.0
    assert recovery['next_night_difference_hours']==1.5
    assert recovery['verdict']=='Longer nights tend to follow short nights'
    assert 'not proof' in recovery['note']
    assert 'not a medical measure' in recovery['note']

def test_recovery_pattern_gap_breaks_pair_and_too_few():
    from app import analyze_log
    # Dec 15 is missing, so the short Dec 14 night does not pair
    # with Dec 16. That leaves no after short pairs, so no verdict.
    rows=[{'date':d,'hours':h} for d,h in
          [('2026-12-14',7),('2026-12-16',10),
           ('2026-12-17',9),('2026-12-18',9)]]
    recovery=analyze_log(rows,target_hours=9)['recovery_pattern']
    assert recovery['consecutive_pairs']==2
    assert recovery['pairs_skipped_for_missing_dates']==1
    assert recovery['after_under']['pairs']==0
    assert recovery['after_under']['avg_next_hours'] is None
    assert recovery['verdict'] is None
    assert recovery['next_night_difference_hours'] is None
    empty=analyze_log([],target_hours=9)['recovery_pattern']
    assert empty['nights']==0 and empty['verdict'] is None

def test_night_to_night_variability_zigzag_week():
    from app import analyze_log
    # Changes are +3, -1, -2, +3, -1 and 0 hours. The average
    # absolute change is 10/6 = 1.67 hours and the median absolute
    # change is 1.5 hours, even though the week averages fine.
    rows=[{'date':f'2026-12-{14+i:02d}','hours':h}
          for i,h in enumerate([7,10,9,7,10,9,9])]
    variability=analyze_log(rows,target_hours=9)[
        'night_to_night_variability']
    assert variability['consecutive_pairs']==6
    assert variability['pairs_skipped_for_missing_dates']==0
    assert variability['mean_absolute_change_hours']==1.67
    assert variability['median_absolute_change_hours']==1.5
    assert variability['largest_increase']=={
        'from_date':'2026-12-14','to_date':'2026-12-15',
        'from_hours':7.0,'to_hours':10.0,'change_hours':3.0}
    assert variability['largest_decrease']=={
        'from_date':'2026-12-16','to_date':'2026-12-17',
        'from_hours':9.0,'to_hours':7.0,'change_hours':-2.0}
    assert variability['percent_changing_an_hour_or_more']==83.3
    assert variability['percent_within_half_hour']==16.7
    assert variability['verdict']=='Big night to night swings'
    assert 'not a medical measure' in variability['note']

def test_night_to_night_variability_steady_gap_and_too_few():
    from app import analyze_log
    # Small wiggles around 8.6 hours: changes of 0.2, 0.1, 0.2 and
    # 0.1 hours average 0.15, so the verdict is steady and every
    # pair stays within half an hour.
    rows=[{'date':f'2026-12-{14+i:02d}','hours':h}
          for i,h in enumerate([8.5,8.7,8.6,8.8,8.7])]
    variability=analyze_log(rows,target_hours=9)[
        'night_to_night_variability']
    assert variability['mean_absolute_change_hours']==0.15
    assert variability['percent_changing_an_hour_or_more']==0.0
    assert variability['percent_within_half_hour']==100.0
    assert variability['verdict']=='Steady from night to night'
    # Dec 15 is missing, so the 7 to 10 hour jump is not a pair.
    # That leaves only two pairs, under the minimum of three.
    gapped=[{'date':d,'hours':h} for d,h in
            [('2026-12-14',7),('2026-12-16',10),
             ('2026-12-17',9),('2026-12-18',9)]]
    variability=analyze_log(gapped,target_hours=9)[
        'night_to_night_variability']
    assert variability['consecutive_pairs']==2
    assert variability['pairs_skipped_for_missing_dates']==1
    assert variability['mean_absolute_change_hours'] is None
    assert variability['verdict'] is None
    empty=analyze_log([],target_hours=9)['night_to_night_variability']
    assert empty['nights']==0 and empty['verdict'] is None

def test_debt_repayment_plan_horizons_and_paces():
    from app import analyze_log
    # Seven 8 hour nights against a 9 hour target leave a 7 hour
    # shortfall. Clearing it evenly takes 2.33 extra hours a night
    # for 3 nights, 1.0 for 7 nights, or 0.5 for 14 nights.
    rows=[{'date':f'2026-12-{d:02d}','hours':8} for d in range(14,21)]
    plan=analyze_log(rows,target_hours=9)['debt_repayment_plan']
    assert plan['status']=='debt' and plan['sleep_debt_hours']==7.0
    assert plan['last_logged_date']=='2026-12-20'
    assert [h['extra_hours_per_night'] for h in plan['horizons']]==[
        2.33,1.0,0.5]
    assert [h['extra_minutes_per_night'] for h in plan['horizons']]==[
        140,60,30]
    assert [h['within_one_hour_a_night'] for h in plan['horizons']]==[
        False,True,True]
    assert [h['finish_date'] for h in plan['horizons']]==[
        '2026-12-23','2026-12-27','2027-01-03']
    assert [(p['extra_hours_per_night'],p['nights_needed'],
             p['finish_date']) for p in plan['paces']]==[
        (0.5,14,'2027-01-03'),(1.0,7,'2026-12-27')]
    assert plan['verdict']==(
        'Clears within a week, but needs up to an hour a night')
    assert 'does not literally repay' in plan['note']

def test_debt_repayment_plan_surplus_too_few_and_big_debt():
    from app import analyze_log
    # Nights ahead of target in total need no repayment plan.
    ahead=[{'date':f'2026-12-{d:02d}','hours':9.5}
           for d in range(14,21)]
    plan=analyze_log(ahead,target_hours=9)['debt_repayment_plan']
    assert plan['status']=='no_debt' and plan['surplus_hours']==3.5
    assert plan['horizons']==[] and plan['paces']==[]
    assert plan['verdict']=='No shortfall to clear'
    # Fewer than 3 nights stays quiet, including an empty log.
    few=analyze_log(ahead[:2],target_hours=9)['debt_repayment_plan']
    assert few['status']=='insufficient_data' and few['verdict'] is None
    empty=analyze_log([],target_hours=9)['debt_repayment_plan']
    assert empty['nights']==0 and empty['status']=='insufficient_data'
    # A 21 hour shortfall cannot clear in two weeks at an hour a
    # night, and the verdict says so instead of promising a fix.
    rough=[{'date':f'2026-12-{d:02d}','hours':6}
           for d in range(14,21)]
    big=analyze_log(rough,target_hours=9)['debt_repayment_plan']
    assert big['sleep_debt_hours']==21.0
    assert big['horizons'][2]['extra_hours_per_night']==1.5
    assert big['paces'][0]['nights_needed']==42
    assert big['paces'][0]['finish_date']=='2027-01-31'
    assert big['verdict']==(
        'Too much for two weeks, steady nights matter more')
