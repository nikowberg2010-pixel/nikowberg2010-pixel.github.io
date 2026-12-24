"""Sleep Calculator. Run python app.py, open http://127.0.0.1:5004"""
import json, math
from datetime import datetime, timedelta
from pathlib import Path
from flask import Flask, jsonify, request
app=Flask(__name__); DATA=Path(__file__).resolve().parent/'data'; DATA.mkdir(exist_ok=True)
LOG=DATA/'sleep_log.json'

def parse_time(value):
    return datetime.strptime(value,'%H:%M')
def fmt(dt): return dt.strftime('%I:%M %p').lstrip('0')
def _label(age,cycles):
    if age<18 and cycles==6: return 'Best for teens'
    if cycles==4: return 'Too little for most teens' if age<18 else 'Short night'
    if cycles==7: return 'Long night, more than most people need'
    return 'Good option'
def calculate(data):
    mode=data.get('mode','wake'); latency=int(data.get('latency',15)); age=int(data.get('age',16))
    if mode not in ('wake','bed'): raise ValueError('Mode must be wake or bed.')
    if not 0<=latency<=120: raise ValueError('Minutes to fall asleep must be between 0 and 120.')
    if not 5<=age<=100: raise ValueError('Age must be between 5 and 100.')
    target=9 if age<18 else 8
    options=[]
    if mode=='wake':
        wake=parse_time(data['wake_time'])
        for cycles in range(4,8):
            sleep_min=cycles*90; bed=wake-timedelta(minutes=sleep_min+latency)
            options.append({'cycles':cycles,'sleep_hours':sleep_min/60,'bedtime':fmt(bed),'wake_time':fmt(wake),
                            'label':_label(age,cycles)})
        recommended=next((o for o in options if o['cycles']==(6 if age<18 else 5)),options[-1])
    else:
        bed=parse_time(data['bedtime'])
        for cycles in range(4,8):
            sleep_min=cycles*90; wake=bed+timedelta(minutes=sleep_min+latency)
            options.append({'cycles':cycles,'sleep_hours':sleep_min/60,'bedtime':fmt(bed),'wake_time':fmt(wake),
                            'label':_label(age,cycles)})
        recommended=next((o for o in options if o['cycles']==(6 if age<18 else 5)),options[-1])
    bed_dt=parse_time(datetime.strptime(recommended['bedtime'],'%I:%M %p').strftime('%H:%M'))
    wake_dt=parse_time(datetime.strptime(recommended['wake_time'],'%I:%M %p').strftime('%H:%M'))
    # Nap timing suggestion, anchored to the recommended wake and bed
    # times. The window opens about 6 hours after waking, which lands in
    # the early afternoon for a normal school or work wake up, and it
    # closes so a nap ends at least 6 hours before bedtime, because a
    # late nap can make falling asleep at night harder. Two lengths are
    # offered: a short 20 minute nap, and a full 90 minute cycle to match
    # the cycle length used above. Each gets the latest start time that
    # still ends inside the window. This is a planning summary from
    # simple timing rules, not medical advice, and a nap is not a
    # substitute for a full night of sleep.
    awake_minutes=(bed_dt-wake_dt).seconds//60
    nap_start_offset=360  # minutes after waking
    nap_latest_end_offset=awake_minutes-360  # ends 6 hours before bed
    def nap_option(minutes,label):
        latest_start=nap_latest_end_offset-minutes
        return {'minutes':minutes,'label':label,
                'start_by':fmt(wake_dt+timedelta(minutes=latest_start)),
                'fits_window':latest_start>=nap_start_offset}
    nap_window={'suggested_start':fmt(wake_dt+timedelta(minutes=nap_start_offset)),
      'latest_end':fmt(wake_dt+timedelta(minutes=nap_latest_end_offset)),
      'options':[nap_option(20,'Short nap'),nap_option(90,'Full cycle nap')],
      'note':('Planning summary only, not medical advice. The window '
              'starts about 6 hours after waking and ends at least 6 '
              'hours before bedtime, so a nap is less likely to push '
              'bedtime later. A nap does not replace a full night of '
              'sleep.')}
    return {'options':options,'recommended':recommended,'target_hours':target,
      'nap_window':nap_window,
      'wind_down':fmt(bed_dt-timedelta(minutes=60)),'screens_dim':fmt(bed_dt-timedelta(minutes=30)),
      'caffeine_cutoff':fmt(bed_dt-timedelta(hours=8)),
      'note':'90 minutes is an average cycle, real cycles run roughly 70 to 120 minutes and vary through the night. Use this as a planning guide and adjust by how rested you feel.'}
def _rested_summary(recent):
    """Compare hours slept on nights rated rested versus nights rated poor.

    This is a pattern in your own log, not proof that a certain number of
    hours causes a rested morning. It stays quiet until enough nights are
    rated, and it needs both kinds of night before it compares anything.
    """
    rated=[r for r in recent if r.get('rested') is not None]
    for r in rated:
        if not 1<=float(r['rested'])<=5: raise ValueError('Rested score must be 1 to 5.')
    well=[r['hours'] for r in rated if float(r['rested'])>=4]
    poorly=[r['hours'] for r in rated if float(r['rested'])<=2]
    avg_well=round(sum(well)/len(well),2) if well else None
    avg_poorly=round(sum(poorly)/len(poorly),2) if poorly else None
    difference=round(avg_well-avg_poorly,2) if well and poorly else None
    if len(rated)<5:
        note='Rate at least 5 nights before reading anything into rested scores.'
    elif difference is None:
        note='Your rated nights are all on one side so far, so there is nothing to compare yet.'
    else:
        note=(f'Nights you rated 4 or 5 averaged {avg_well} hours, nights you rated '
              f'1 or 2 averaged {avg_poorly} hours. That is a pattern in your log, '
              'not proof that more hours caused the rested mornings.')
    return {'rated_nights':len(rated),
            'average_rested':round(sum(float(r['rested']) for r in rated)/len(rated),2) if rated else None,
            'nights_rested_well':len(well),'nights_rested_poorly':len(poorly),
            'avg_hours_rested_well':avg_well,'avg_hours_rested_poorly':avg_poorly,
            'hours_difference':difference,'note':note}
def _weekday_weekend(recent):
    """Compare average hours on weekday nights against weekend nights.

    The logged date decides the group, so Friday and Saturday dates
    count as weekend nights. A big gap means the weekend is repaying
    weekday debt, which usually means weekday nights are too short.
    Needs at least two nights on each side before it compares.
    """
    weekday=[r['hours'] for r in recent
             if datetime.strptime(r['date'],'%Y-%m-%d').weekday()<4]
    weekend=[r['hours'] for r in recent
             if datetime.strptime(r['date'],'%Y-%m-%d').weekday()>=4]
    avg_wd=round(sum(weekday)/len(weekday),2) if weekday else None
    avg_we=round(sum(weekend)/len(weekend),2) if weekend else None
    gap=round(avg_we-avg_wd,2) if len(weekday)>=2 and len(weekend)>=2 else None
    if gap is None:
        note='Log at least two weekday and two weekend nights to compare them.'
    elif gap>=1:
        note=(f'Weekend nights average {gap} hours more than weekday nights. '
              'That usually means weekday nights are running short and the '
              'weekend is paying the debt back.')
    elif gap<=-1:
        note='Weekend nights are shorter than weekday nights in this log.'
    else:
        note='Weekday and weekend nights are close, which keeps your body clock steady.'
    return {'weekday_nights':len(weekday),'weekend_nights':len(weekend),
            'avg_weekday_hours':avg_wd,'avg_weekend_hours':avg_we,
            'weekend_minus_weekday_hours':gap,'note':note}


def _clock_minutes(value):
    """Minutes after midnight for an HH:MM clock time, validated."""
    dt=datetime.strptime(value,'%H:%M')  # raises on a bad time
    return dt.hour*60+dt.minute
def _midpoint_minutes(bedtime,wake_time):
    """Middle of the sleep period, in minutes after midnight.

    Bedtime is usually before midnight and wake time after it, so the
    duration is taken modulo a day. A 11 PM to 7 AM night has its
    midpoint at 3 AM, not at 3 PM.
    """
    bed=_clock_minutes(bedtime); wake=_clock_minutes(wake_time)
    duration=(wake-bed)%1440
    if duration==0: raise ValueError('Bedtime and wake time cannot be the same.')
    return (bed+duration/2)%1440,duration/60
def _circular_mean_minutes(values):
    """Average clock times correctly across midnight.

    A plain average of 11:50 PM and 12:10 AM lands near noon. Averaging
    the angles on a 24 hour circle lands near midnight, as it should.
    """
    angles=[2*math.pi*v/1440 for v in values]
    x=sum(math.cos(a) for a in angles)/len(angles)
    y=sum(math.sin(a) for a in angles)/len(angles)
    return (math.atan2(y,x)%(2*math.pi))*1440/(2*math.pi)
def _fmt_minutes(minutes):
    total=int(round(minutes))%1440
    return fmt(datetime(2000,1,1,total//60,total%60))
def _social_jetlag(recent):
    """Weekend sleep midpoint minus weekday sleep midpoint.

    Social jetlag is how far your body clock shifts on weekends. It
    needs bed and wake times, which older log rows do not have, so rows
    without both times are skipped and counted. Needs at least two
    timed nights on each side before it compares. The shift is also
    broken down into its two halves: how far bedtime moves and how
    far wake time moves, each averaged on the 24 hour circle so
    times either side of midnight compare correctly. The midpoint
    shift is about half of those two shifts added together, and the
    gap between them is the change in time in bed, so the readout
    can say whether a later weekend clock comes mostly from staying
    up later, sleeping in later, or both moving together. That is
    descriptive only. This is a planning summary from your own log,
    not a medical measure.
    """
    weekday=[]; weekend=[]; untimed=0
    for r in recent:
        if not r.get('bedtime') or not r.get('wake_time'):
            untimed+=1; continue
        midpoint,time_in_bed=_midpoint_minutes(r['bedtime'],r['wake_time'])
        group=weekend if datetime.strptime(r['date'],'%Y-%m-%d').weekday()>=4 else weekday
        group.append({'midpoint':midpoint,'bed':_clock_minutes(r['bedtime']),
                      'wake':_clock_minutes(r['wake_time']),
                      'time_in_bed_hours':time_in_bed})
    base={'weekday_timed_nights':len(weekday),'weekend_timed_nights':len(weekend),
          'nights_without_times':untimed}
    if len(weekday)<2 or len(weekend)<2:
        return {**base,'weekday_midpoint':None,'weekend_midpoint':None,
                'social_jetlag_hours':None,'midpoint_shift_minutes':None,
                'weekday_bedtime':None,'weekend_bedtime':None,
                'weekday_wake_time':None,'weekend_wake_time':None,
                'bedtime_shift_minutes':None,'wake_shift_minutes':None,
                'bedtime_contribution_minutes':None,
                'wake_contribution_minutes':None,
                'weekday_time_in_bed_hours':None,
                'weekend_time_in_bed_hours':None,
                'time_in_bed_difference_minutes':None,
                'shift_driver':None,'driver_note':None,
                'note':'Log bed and wake times for at least two weekday and two '
                       'weekend nights to estimate social jetlag.'}
    def signed_shift(weekend_mean,weekday_mean):
        return ((weekend_mean-weekday_mean+720)%1440)-720
    wd=_circular_mean_minutes([n['midpoint'] for n in weekday])
    we=_circular_mean_minutes([n['midpoint'] for n in weekend])
    wd_bed=_circular_mean_minutes([n['bed'] for n in weekday])
    we_bed=_circular_mean_minutes([n['bed'] for n in weekend])
    wd_wake=_circular_mean_minutes([n['wake'] for n in weekday])
    we_wake=_circular_mean_minutes([n['wake'] for n in weekend])
    diff=signed_shift(we,wd)  # signed shift, weekend later is positive
    bed_shift=signed_shift(we_bed,wd_bed)
    wake_shift=signed_shift(we_wake,wd_wake)
    wd_in_bed=sum(n['time_in_bed_hours'] for n in weekday)/len(weekday)
    we_in_bed=sum(n['time_in_bed_hours'] for n in weekend)/len(weekend)
    hours=round(diff/60,2)
    if abs(hours)<0.5:
        note='Your sleep midpoint barely moves on weekends, so your body clock stays steady.'
    elif hours>0:
        note=(f'Your sleep midpoint shifts {hours} hours later on weekends. '
              'That is the social jetlag pattern: a later weekend clock makes '
              'Monday wake ups feel earlier than they are.')
    else:
        note=f'Your sleep midpoint shifts {abs(hours)} hours earlier on weekends.'
    # Which half of the night moves the midpoint. Each shift
    # contributes about half of itself to the midpoint shift, so
    # comparing the two contributions says where the shift comes
    # from. Opposite signs mean the halves pull against each
    # other, which mostly changes time in bed, not the midpoint.
    direction='later' if diff>0 else 'earlier'
    if bed_shift*wake_shift<0 and min(abs(bed_shift),abs(wake_shift))>=30:
        driver='Bedtime and wake time pull in opposite directions'
    elif abs(diff)<15:
        driver='Barely moves'
    elif abs(wake_shift)>=1.5*abs(bed_shift):
        driver=f'Mostly the {direction} weekend wake time'
    elif abs(bed_shift)>=1.5*abs(wake_shift):
        driver=f'Mostly the {direction} weekend bedtime'
    else:
        driver=f'Bedtime and wake time both move {direction} together'
    driver_note=(f'Weekend bedtime averages {_fmt_minutes(we_bed)} against '
                 f'{_fmt_minutes(wd_bed)} on weekday nights '
                 f'({round(bed_shift):+d} minutes) and weekend wake time '
                 f'averages {_fmt_minutes(we_wake)} against '
                 f'{_fmt_minutes(wd_wake)} ({round(wake_shift):+d} minutes), '
                 f'so time in bed averages {round(we_in_bed,2)} hours on '
                 f'weekend nights against {round(wd_in_bed,2)} on weekday '
                 'nights. Time in bed is bed to wake time, not proven '
                 'time asleep. Descriptive only, planning summary only, '
                 'not a medical measure.')
    return {**base,'weekday_midpoint':_fmt_minutes(wd),'weekend_midpoint':_fmt_minutes(we),
            'social_jetlag_hours':hours,'midpoint_shift_minutes':round(diff,1),
            'weekday_bedtime':_fmt_minutes(wd_bed),
            'weekend_bedtime':_fmt_minutes(we_bed),
            'weekday_wake_time':_fmt_minutes(wd_wake),
            'weekend_wake_time':_fmt_minutes(we_wake),
            'bedtime_shift_minutes':round(bed_shift,1),
            'wake_shift_minutes':round(wake_shift,1),
            'bedtime_contribution_minutes':round(bed_shift/2,1),
            'wake_contribution_minutes':round(wake_shift/2,1),
            'weekday_time_in_bed_hours':round(wd_in_bed,2),
            'weekend_time_in_bed_hours':round(we_in_bed,2),
            'time_in_bed_difference_minutes':round(60*(we_in_bed-wd_in_bed),1),
            'shift_driver':driver,'driver_note':driver_note,'note':note}

def _regularity_stats(values):
    """Circular mean, stdev and shortest arc spread for clock minutes.

    Shared by wake time and bedtime regularity. Deviations are the
    signed shortest distance around the 24 hour circle from the mean,
    and the spread is the shortest arc covering every value, found by
    locating the biggest gap between neighbours when wrapping past
    midnight. That way 11:50 PM and 12:10 AM read as 20 minutes
    apart, not almost a day apart.
    """
    mean=_circular_mean_minutes(values)
    deviations=[((v-mean+720)%1440)-720 for v in values]
    stdev=math.sqrt(sum(d*d for d in deviations)/len(deviations))
    ordered=sorted(values)
    gaps=[((ordered[(i+1)%len(ordered)]-ordered[i])%1440,i) for i in range(len(ordered))]
    biggest_gap,start_index=max(gaps)
    return {'mean':mean,'stdev':stdev,'spread':1440-biggest_gap,
            'earliest':ordered[(start_index+1)%len(ordered)],
            'latest':ordered[start_index]}
def _regularity_verdict(stdev):
    if stdev<=15: return 'Very regular'
    if stdev<=30: return 'Fairly regular'
    if stdev<=60: return 'Varies a fair amount'
    return 'Very irregular'
def _wake_regularity(recent):
    """How steady wake up times are, from the logged wake times.

    Wake times are clock times, so this uses circular handling: the
    typical wake time is the circular mean, each night's deviation is
    the signed shortest distance around the 24 hour circle from that
    mean, and the spread is the shortest arc covering every wake time.
    That way 11:50 PM and 12:10 AM read as 20 minutes apart, not almost
    a day apart. Needs at least 3 timed nights before it gives a verdict.
    This is a planning summary from your own log, not a medical measure.
    """
    wakes=[_clock_minutes(r['wake_time']) for r in recent if r.get('wake_time')]
    base={'timed_nights':len(wakes),'nights_without_times':len(recent)-len(wakes)}
    if len(wakes)<3:
        return {**base,'typical_wake_time':None,'stdev_minutes':None,
                'spread_minutes':None,'earliest_wake_time':None,
                'latest_wake_time':None,'verdict':None,
                'note':'Log wake times for at least 3 nights to see how '
                       'regular your wake up time is.'}
    stats=_regularity_stats(wakes)
    mean,stdev,spread=stats['mean'],stats['stdev'],stats['spread']
    earliest,latest=stats['earliest'],stats['latest']
    verdict=_regularity_verdict(stdev)
    note=(f'Wake times typically swing about {round(stdev)} minutes around '
          f'{_fmt_minutes(mean)}, from {_fmt_minutes(earliest)} to '
          f'{_fmt_minutes(latest)}. A steadier wake time usually makes '
          'mornings feel more predictable. Planning summary only, not a '
          'medical measure.')
    return {**base,'typical_wake_time':_fmt_minutes(mean),
            'stdev_minutes':round(stdev,1),'spread_minutes':spread,
            'earliest_wake_time':_fmt_minutes(earliest),
            'latest_wake_time':_fmt_minutes(latest),
            'verdict':verdict,'note':note}

def _bedtime_regularity(recent):
    """How steady bedtimes (sleep onset) are, from the logged bedtimes.

    Wake regularity alone can hide a drifting bedtime that is quietly
    eating the night from the front, so this mirrors it for bedtime:
    circular mean as the typical bedtime, stdev of the signed
    shortest deviations from that mean, and the shortest arc spread
    from earliest to latest. Circular handling matters most here,
    because bedtimes often straddle midnight and 11:50 PM to 12:10 AM
    must read as 20 minutes apart. Needs at least 3 timed nights
    before it gives a verdict. This is a planning summary from your
    own log, not a medical measure.
    """
    beds=[_clock_minutes(r['bedtime']) for r in recent if r.get('bedtime')]
    base={'timed_nights':len(beds),'nights_without_times':len(recent)-len(beds)}
    if len(beds)<3:
        return {**base,'typical_bedtime':None,'stdev_minutes':None,
                'spread_minutes':None,'earliest_bedtime':None,
                'latest_bedtime':None,'verdict':None,
                'note':'Log bedtimes for at least 3 nights to see how '
                       'regular your bedtime is.'}
    stats=_regularity_stats(beds)
    verdict=_regularity_verdict(stats['stdev'])
    note=(f'Bedtimes typically swing about {round(stats["stdev"])} minutes '
          f'around {_fmt_minutes(stats["mean"])}, from '
          f'{_fmt_minutes(stats["earliest"])} to '
          f'{_fmt_minutes(stats["latest"])}. A steadier bedtime usually '
          'makes falling asleep feel more predictable, and a late bedtime '
          'with a fixed wake time quietly shortens the night. Planning '
          'summary only, not a medical measure.')
    return {**base,'typical_bedtime':_fmt_minutes(stats['mean']),
            'stdev_minutes':round(stats['stdev'],1),
            'spread_minutes':stats['spread'],
            'earliest_bedtime':_fmt_minutes(stats['earliest']),
            'latest_bedtime':_fmt_minutes(stats['latest']),
            'verdict':verdict,'note':note}

def _sleep_efficiency(recent):
    """Share of time in bed actually spent asleep, from timed log rows.

    Time in bed comes from the logged bed and wake times, and the hours
    field is taken as time asleep, so efficiency is asleep divided by
    time in bed. The average is weighted by totals, not a plain mean of
    nightly percents, so a short night cannot skew it as much. A row
    where hours asleep exceed time in bed cannot be right as entered
    (a nap folded into the hours is the usual cause), so those rows are
    excluded and counted instead of quietly capped. About 85 percent is
    a commonly cited general mark. This is a planning summary from your
    own log, not a medical measure, and it says nothing about why awake
    time in bed happened.
    """
    usable=[]; inconsistent=0; untimed=0
    for r in recent:
        if not r.get('bedtime') or not r.get('wake_time'):
            untimed+=1; continue
        _midpoint,time_in_bed=_midpoint_minutes(r['bedtime'],r['wake_time'])
        if r['hours']>time_in_bed+0.01:
            inconsistent+=1; continue
        usable.append((r['hours'],time_in_bed))
    base={'timed_nights':len(usable),'nights_without_times':untimed,
          'inconsistent_nights':inconsistent}
    if len(usable)<3:
        return {**base,'efficiency_percent':None,'avg_time_in_bed_hours':None,
                'avg_hours_asleep':None,'avg_awake_in_bed_minutes':None,
                'verdict':None,
                'note':'Log bed and wake times plus hours asleep for at '
                       'least 3 nights to estimate sleep efficiency.'}
    asleep=sum(a for a,_t in usable); in_bed=sum(t for _a,t in usable)
    efficiency=round(100*asleep/in_bed,1)
    awake_minutes=round(60*(in_bed-asleep)/len(usable))
    if efficiency>=85:
        verdict='At or above the commonly cited 85 percent mark'
    elif efficiency>=75:
        verdict='Below the commonly cited 85 percent mark'
    else:
        verdict='Well below the commonly cited 85 percent mark'
    note=(f'Of about {round(in_bed/len(usable),2)} hours in bed a night, '
          f'about {round(asleep/len(usable),2)} were asleep, leaving '
          f'roughly {awake_minutes} minutes awake in bed. That assumes '
          'the logged hours are time asleep, not time in bed. Planning '
          'summary only, not a medical measure.')
    if inconsistent:
        note+=(f' {inconsistent} night(s) were left out because hours '
               'asleep were more than the time between bed and wake '
               'times, which usually means a nap was folded in.')
    return {**base,'efficiency_percent':efficiency,
            'avg_time_in_bed_hours':round(in_bed/len(usable),2),
            'avg_hours_asleep':round(asleep/len(usable),2),
            'avg_awake_in_bed_minutes':awake_minutes,
            'verdict':verdict,'note':note}

def _sleep_timing_drift(recent):
    """Is the sleep midpoint sliding earlier or later night by night?

    Averages hide direction: a week of bedtimes creeping 10 minutes
    later each night can average out fine while the schedule is clearly
    heading somewhere. This fits a least squares line to the sleep
    midpoint of each timed night against its date, so the slope is the
    drift in minutes per day, and projects that line 7 days past the
    last logged night. Midpoints are unwrapped relative to the first
    night, so a midpoint crossing midnight does not look like a jump
    of almost a day. Needs at least 4 timed nights. A projection is
    just the recent trend extended, not a prediction, and this is a
    planning summary from your own log, not a medical measure.
    """
    points=[]; untimed=0
    for r in recent:
        if not r.get('bedtime') or not r.get('wake_time'):
            untimed+=1; continue
        midpoint,_hours=_midpoint_minutes(r['bedtime'],r['wake_time'])
        points.append((datetime.strptime(r['date'],'%Y-%m-%d').date(),midpoint))
    base={'timed_nights':len(points),'nights_without_times':untimed}
    if len(points)<4:
        return {**base,'drift_minutes_per_day':None,'span_days':0,
                'total_shift_minutes':None,'latest_midpoint':None,
                'projected_midpoint_in_7_days':None,'verdict':None,
                'note':'Log bed and wake times for at least 4 nights to '
                       'see whether your sleep timing is drifting.'}
    first_day,first_mid=points[0]
    xs=[(d-first_day).days for d,_m in points]
    ys=[first_mid+((m-first_mid+720)%1440)-720 for _d,m in points]
    span=xs[-1]-xs[0]
    mx=sum(xs)/len(xs); my=sum(ys)/len(ys)
    slope=sum((x-mx)*(y-my) for x,y in zip(xs,ys))/sum((x-mx)**2 for x in xs)
    intercept=my-slope*mx
    projected=intercept+slope*(xs[-1]+7)
    if abs(slope)<2: verdict='Holding steady'
    elif slope>0: verdict='Drifting later'
    else: verdict='Drifting earlier'
    if verdict=='Holding steady':
        note=('Your sleep midpoint is not sliding in one direction, '
              f'about {abs(round(slope,1))} minutes a day. Planning '
              'summary only, not a medical measure.')
    else:
        direction='later' if slope>0 else 'earlier'
        note=(f'Your sleep midpoint is drifting about '
              f'{abs(round(slope,1))} minutes {direction} each day. If '
              f'that trend kept up for another week it would sit near '
              f'{_fmt_minutes(projected)}, which is the recent trend '
              'extended, not a prediction. Planning summary only, not '
              'a medical measure.')
    return {**base,'drift_minutes_per_day':round(slope,1),'span_days':span,
            'total_shift_minutes':round(slope*span),
            'latest_midpoint':_fmt_minutes(points[-1][1]),
            'projected_midpoint_in_7_days':_fmt_minutes(projected),
            'verdict':verdict,'note':note}

def _core_sleep_window(recent):
    """The part of the night every timed log row shares.

    Regularity stats describe bedtime and wake time separately. This
    intersects the actual bed to wake windows, so it answers a
    different question: is there a core stretch that is asleep time
    on every logged night, and how much of an average night is it?
    Starts are unwrapped onto a noon to noon timeline, so a bedtime
    before midnight and one just after it sit minutes apart and the
    intersection can cross midnight without wrapping errors. That
    means a bedtime before noon is treated as after midnight, which
    fits night sleep and not daytime naps. The window is time in
    bed, not proven time asleep. Needs at least 3 timed nights.
    Planning summary only, not a medical measure.
    """
    starts=[]; ends=[]; untimed=0
    for r in recent:
        if not r.get('bedtime') or not r.get('wake_time'):
            untimed+=1; continue
        bed=_clock_minutes(r['bedtime']); wake=_clock_minutes(r['wake_time'])
        duration=(wake-bed)%1440
        start=bed if bed>=720 else bed+1440
        starts.append(start); ends.append(start+duration)
    base={'timed_nights':len(starts),'nights_without_times':untimed}
    if len(starts)<3:
        return {**base,'core_start':None,'core_end':None,
                'core_minutes':None,'core_hours':None,
                'average_window_hours':None,'percent_of_average':None,
                'latest_bedtime':None,'earliest_wake_time':None,
                'verdict':None,
                'note':'Log bed and wake times for at least 3 nights to '
                       'see the core window every night shares.'}
    core_start=max(starts); core_end=min(ends)
    average_minutes=sum(e-s for s,e in zip(starts,ends))/len(starts)
    average_hours=round(average_minutes/60,2)
    if core_end<=core_start:
        return {**base,'core_start':None,'core_end':None,
                'core_minutes':0,'core_hours':0.0,
                'average_window_hours':average_hours,
                'percent_of_average':0.0,
                'latest_bedtime':_fmt_minutes(core_start),
                'earliest_wake_time':_fmt_minutes(core_end),
                'verdict':'No shared core window',
                'note':(f'No part of the night is shared by every timed '
                        f'night: the latest bedtime, {_fmt_minutes(core_start)}, '
                        f'is at or after the earliest wake time, '
                        f'{_fmt_minutes(core_end)}. Planning summary only, '
                        'not a medical measure.')}
    core_minutes=core_end-core_start
    percent=round(100*core_minutes/average_minutes,1)
    if percent>=85: verdict='Very consistent window'
    elif percent>=70: verdict='Fairly consistent window'
    elif percent>=50: verdict='Window moves a fair amount'
    else: verdict='Window moves a lot'
    note=(f'Every timed night shares {_fmt_minutes(core_start)} to '
          f'{_fmt_minutes(core_end)}, about {round(core_minutes/60,2)} hours, '
          f'which is {percent}% of the average {average_hours} hour bed to '
          'wake window. The shared window is time in bed, not proven time '
          'asleep, and bedtimes before noon are treated as after midnight. '
          'Planning summary only, not a medical measure.')
    return {**base,'core_start':_fmt_minutes(core_start),
            'core_end':_fmt_minutes(core_end),
            'core_minutes':core_minutes,
            'core_hours':round(core_minutes/60,2),
            'average_window_hours':average_hours,
            'percent_of_average':percent,
            'latest_bedtime':_fmt_minutes(core_start),
            'earliest_wake_time':_fmt_minutes(core_end),
            'verdict':verdict,'note':note}

def _percentile(ordered,fraction):
    """Percentile by linear interpolation between closest ranks."""
    rank=fraction*(len(ordered)-1)
    low=math.floor(rank); high=math.ceil(rank)
    if low==high: return ordered[low]
    return ordered[low]+(ordered[high]-ordered[low])*(rank-low)
def _duration_distribution(recent,target_hours=9):
    """Median, quartiles and hour bands for logged sleep duration.

    The average can be pulled up by one long catch up night, so the
    median shows the typical night and the middle half (first to
    third quartile) shows where most nights land. The bands are
    descriptive only, not health thresholds: under 6 hours, then
    hourly bands up to 9 hours or more, with a night exactly on a
    boundary counted in the higher band. Needs at least 5 nights,
    because quartiles from fewer nights say very little. Planning
    summary only, not a medical measure.
    """
    hours=sorted(r['hours'] for r in recent); n=len(hours)
    if n<5:
        return {'nights':n,'median_hours':None,'q1_hours':None,
                'q3_hours':None,'iqr_hours':None,'bands':[],
                'verdict':None,
                'note':'Log at least 5 nights to see the distribution '
                       'of sleep duration.'}
    median=_percentile(hours,0.5); q1=_percentile(hours,0.25)
    q3=_percentile(hours,0.75)
    edges=[(None,6,'Under 6 hours'),(6,7,'6 to under 7 hours'),
           (7,8,'7 to under 8 hours'),(8,9,'8 to under 9 hours'),
           (9,None,'9 hours or more')]
    bands=[]
    for low,high,label in edges:
        count=sum(1 for h in hours
                  if (low is None or h>=low) and (high is None or h<high))
        bands.append({'label':label,'nights':count,
                      'percent':round(100*count/n,1)})
    if median>=float(target_hours):
        verdict='Typical night meets the target'
    elif median>=float(target_hours)-1:
        verdict='Typical night is within an hour of the target'
    else:
        verdict='Typical night is more than an hour under the target'
    note=(f'Half of these {n} nights were {round(median,2)} hours or '
          f'less, and the middle half ran from {round(q1,2)} to '
          f'{round(q3,2)} hours. The median is the typical night, so '
          'one long catch up night cannot pull it up the way it can '
          'pull the average. The hour bands are descriptive only, '
          'not health thresholds. Planning summary only, not a '
          'medical measure.')
    return {'nights':n,'median_hours':round(median,2),
            'q1_hours':round(q1,2),'q3_hours':round(q3,2),
            'iqr_hours':round(q3-q1,2),'bands':bands,
            'verdict':verdict,'note':note}

def _target_streaks(recent,target_hours=9):
    """Longest runs of nights meeting or missing the target.

    Averages and debt can hide whether short nights come in a block
    or are scattered between full nights. This counts consecutive
    calendar nights at or above the target and consecutive nights
    under it, plus the streak ending on the latest logged night. A
    missing date breaks a run, because an unlogged night cannot be
    assumed to match its neighbours, and ties keep the earliest run.
    Needs at least 3 nights. Descriptive only, a planning summary
    from your own log, not a medical measure.
    """
    target=float(target_hours); n=len(recent)
    if n<3:
        return {'nights':n,'target_hours':target,
                'longest_meeting_streak':None,
                'longest_meeting_start':None,'longest_meeting_end':None,
                'longest_under_streak':None,
                'longest_under_start':None,'longest_under_end':None,
                'current_streak_type':None,'current_streak_nights':None,
                'current_streak_start':None,'latest_date':None,
                'verdict':None,
                'note':'Log at least 3 nights to see streaks of nights '
                       'meeting or missing the target.'}
    def runs(meeting):
        best=None; current=None
        previous_date=None
        for r in recent:
            day=datetime.strptime(r['date'],'%Y-%m-%d').date()
            matches=(r['hours']>=target) if meeting else (r['hours']<target)
            if matches and current and (day-previous_date).days==1:
                current={'nights':current['nights']+1,
                         'start':current['start'],'end':r['date']}
            elif matches:
                current={'nights':1,'start':r['date'],'end':r['date']}
            else:
                current=None
            if current and (best is None or current['nights']>best['nights']):
                best=dict(current)
            previous_date=day
        return best
    meeting_run=runs(True); under_run=runs(False)
    latest=recent[-1]
    current_type='meeting' if latest['hours']>=target else 'under'
    # The current streak is the run ending on the latest date, which
    # is not always the longest run, so recount it directly.
    current_nights=1; current_start=latest['date']
    for earlier,later in zip(reversed(recent[:-1]),reversed(recent[1:])):
        gap=(datetime.strptime(later['date'],'%Y-%m-%d')
             -datetime.strptime(earlier['date'],'%Y-%m-%d')).days
        same=(earlier['hours']>=target)==(latest['hours']>=target)
        if gap!=1 or not same: break
        current_nights+=1; current_start=earlier['date']
    longest_meeting=meeting_run['nights'] if meeting_run else 0
    longest_under=under_run['nights'] if under_run else 0
    if longest_under>=3:
        verdict='Short nights come in a block'
    elif longest_meeting>=3 and current_type=='meeting':
        verdict='On a run of nights meeting the target'
    elif longest_under==0:
        verdict='Every night meets the target'
    else:
        verdict='Short nights are scattered, not a long block'
    note=(f'Longest run meeting the {target} hour target is '
          f'{longest_meeting} night(s)'
          + (f' ({meeting_run["start"]} to {meeting_run["end"]})'
             if meeting_run else '')
          + f', and the longest run under it is {longest_under} '
          'night(s)'
          + (f' ({under_run["start"]} to {under_run["end"]})'
             if under_run else '')
          + f'. The latest night ends a {current_nights} night '
          f'{current_type} streak. A missing date breaks a run. '
          'Descriptive only, planning summary only, not a medical '
          'measure.')
    return {'nights':n,'target_hours':target,
            'longest_meeting_streak':longest_meeting,
            'longest_meeting_start':meeting_run['start'] if meeting_run else None,
            'longest_meeting_end':meeting_run['end'] if meeting_run else None,
            'longest_under_streak':longest_under,
            'longest_under_start':under_run['start'] if under_run else None,
            'longest_under_end':under_run['end'] if under_run else None,
            'current_streak_type':current_type,
            'current_streak_nights':current_nights,
            'current_streak_start':current_start,
            'latest_date':latest['date'],
            'verdict':verdict,'note':note}

def _recovery_pattern(recent,target_hours=9):
    """What the night after a short night looks like in this log.

    Debt and streaks say how much sleep is missing, but not whether
    a short night is usually followed by a longer catch up night or
    by another short one. This pairs each night with the next
    calendar night only, so a missing date breaks the pair instead
    of pairing nights that were not actually back to back, then
    splits the pairs by whether the first night met the target.
    For each side it reports the average next night, the average
    change from the first night, and how often the next night met
    the target. Needs at least two pairs on each side before it
    compares. Descriptive only: a longer night after a short one
    is a pattern in this log, not proof the short night caused it,
    and this is a planning summary, not a medical measure.
    """
    target=float(target_hours)
    groups={'after_under':[],'after_meeting':[]}; skipped_pairs=0
    for previous,following in zip(recent,recent[1:]):
        gap=(datetime.strptime(following['date'],'%Y-%m-%d')
             -datetime.strptime(previous['date'],'%Y-%m-%d')).days
        if gap!=1:
            skipped_pairs+=1; continue
        key='after_under' if previous['hours']<target else 'after_meeting'
        groups[key].append((previous['hours'],following['hours']))
    def summarize(pairs):
        if not pairs:
            return {'pairs':0,'avg_previous_hours':None,
                    'avg_next_hours':None,'avg_change_hours':None,
                    'next_meeting_percent':None}
        return {'pairs':len(pairs),
                'avg_previous_hours':round(
                    sum(p for p,_n in pairs)/len(pairs),2),
                'avg_next_hours':round(
                    sum(n for _p,n in pairs)/len(pairs),2),
                'avg_change_hours':round(
                    sum(n-p for p,n in pairs)/len(pairs),2),
                'next_meeting_percent':round(
                    100*sum(1 for _p,n in pairs if n>=target)/len(pairs),1)}
    after_under=summarize(groups['after_under'])
    after_meeting=summarize(groups['after_meeting'])
    base={'target_hours':target,'nights':len(recent),
          'consecutive_pairs':len(groups['after_under'])
          +len(groups['after_meeting']),
          'pairs_skipped_for_missing_dates':skipped_pairs,
          'after_under':after_under,'after_meeting':after_meeting}
    if len(groups['after_under'])<2 or len(groups['after_meeting'])<2:
        return {**base,'next_night_difference_hours':None,'verdict':None,
                'note':'Log enough back to back nights to get at least '
                       'two nights after a short night and two after a '
                       'night meeting the target. A missing date breaks '
                       'a pair. Descriptive only, planning summary '
                       'only, not a medical measure.'}
    difference=round(after_under['avg_next_hours']
                     -after_meeting['avg_next_hours'],2)
    if difference>=0.5:
        verdict='Longer nights tend to follow short nights'
    elif difference<=-0.5:
        verdict='Short nights tend to follow short nights'
    else:
        verdict='Next night length is similar either way'
    note=(f'After a night under the {target} hour target, the next '
          f'night averaged {after_under["avg_next_hours"]} hours '
          f'({after_under["avg_change_hours"]:+} hours against the '
          f'short night, meeting the target '
          f'{after_under["next_meeting_percent"]}% of the time). '
          f'After a night meeting the target, the next night '
          f'averaged {after_meeting["avg_next_hours"]} hours. That '
          'is a pattern in this log, not proof one night caused the '
          'next. Descriptive only, planning summary only, not a '
          'medical measure.')
    return {**base,'next_night_difference_hours':difference,
            'verdict':verdict,'note':note}

def _night_to_night_variability(recent):
    """How much duration jumps between back to back nights.

    Duration stdev treats the log as a pile of nights and ignores
    order, so a steady slide and a nightly zigzag can score the
    same. This looks at successive differences instead: only pairs
    of consecutive calendar nights count, a missing date breaks the
    pair, and it reports the average absolute change, the biggest
    jump up and down with their dates, and how often the change is
    an hour or more against how often it stays within half an hour.
    Needs at least 3 consecutive pairs. Descriptive only, a pattern
    in this log, planning summary only, not a medical measure, and
    a big swing after a short night can be ordinary catch up.
    """
    pairs=[]; skipped_pairs=0
    for previous,following in zip(recent,recent[1:]):
        gap=(datetime.strptime(following['date'],'%Y-%m-%d')
             -datetime.strptime(previous['date'],'%Y-%m-%d')).days
        if gap!=1:
            skipped_pairs+=1; continue
        pairs.append({'from_date':previous['date'],
                      'to_date':following['date'],
                      'from_hours':previous['hours'],
                      'to_hours':following['hours'],
                      'change_hours':round(
                          following['hours']-previous['hours'],2)})
    base={'nights':len(recent),'consecutive_pairs':len(pairs),
          'pairs_skipped_for_missing_dates':skipped_pairs}
    if len(pairs)<3:
        return {**base,'mean_absolute_change_hours':None,
                'median_absolute_change_hours':None,
                'largest_increase':None,'largest_decrease':None,
                'percent_changing_an_hour_or_more':None,
                'percent_within_half_hour':None,'verdict':None,
                'note':'Log at least 4 back to back nights to see how '
                       'much duration jumps from night to night. A '
                       'missing date breaks a pair. Descriptive only, '
                       'planning summary only, not a medical measure.'}
    absolute=sorted(abs(p['change_hours']) for p in pairs)
    mean_absolute=sum(absolute)/len(absolute)
    median_absolute=_percentile(absolute,0.5)
    largest_increase=max(pairs,key=lambda p:p['change_hours'])
    largest_decrease=min(pairs,key=lambda p:p['change_hours'])
    hour_or_more=sum(1 for v in absolute if v>=1)
    within_half=sum(1 for v in absolute if v<=0.5)
    if mean_absolute<=0.5:
        verdict='Steady from night to night'
    elif mean_absolute<=1:
        verdict='Moderate night to night swings'
    else:
        verdict='Big night to night swings'
    note=(f'Duration changes by {round(mean_absolute,2)} hours on '
          f'average between back to back nights (median change '
          f'{round(median_absolute,2)} hours), with '
          f'{round(100*hour_or_more/len(pairs),1)}% of pairs changing '
          f'by an hour or more and '
          f'{round(100*within_half/len(pairs),1)}% staying within '
          'half an hour. Order matters here, unlike the overall '
          'duration swing, and a big jump up after a short night can '
          'be ordinary catch up. Descriptive only, planning summary '
          'only, not a medical measure.')
    return {**base,
            'mean_absolute_change_hours':round(mean_absolute,2),
            'median_absolute_change_hours':round(median_absolute,2),
            'largest_increase':largest_increase,
            'largest_decrease':largest_decrease,
            'percent_changing_an_hour_or_more':round(
                100*hour_or_more/len(pairs),1),
            'percent_within_half_hour':round(
                100*within_half/len(pairs),1),
            'verdict':verdict,'note':note}

def _debt_repayment_plan(recent,target_hours=9):
    """Turn the net sleep debt into repayment options with dates.

    The capped catch up suggestion above only spreads a shortfall
    over 3 nights, which can hide how unrealistic that pace is after
    a rough week. This prices the same arithmetic debt over 3, 7 and
    14 nights, and the other way around: how many nights clearing it
    takes at half an hour or a full hour extra a night, with the
    finish date counted from the night after the latest logged
    night. Extra sleep does not literally repay a shortfall hour for
    hour, and a long night does not erase a rough week, so this is a
    planning summary for choosing a steadier bedtime, not medical
    advice and not a promise about how rested anyone will feel.
    Needs at least 3 logged nights.
    """
    target=float(target_hours)
    debt=round(target*len(recent)-sum(r['hours'] for r in recent),2)
    base={'nights':len(recent),'target_hours':target,
          'sleep_debt_hours':debt,
          'last_logged_date':recent[-1]['date'] if recent else None}
    if len(recent)<3:
        return {**base,'status':'insufficient_data','surplus_hours':None,
                'horizons':[],'paces':[],'verdict':None,
                'note':'Log at least 3 nights before planning how to '
                       'clear a shortfall. Planning summary only, not '
                       'medical advice.'}
    if debt<=0:
        return {**base,'status':'no_debt',
                'surplus_hours':round(-debt,2),'horizons':[],'paces':[],
                'verdict':'No shortfall to clear',
                'note':('Logged nights meet the target in total, so '
                        'there is no arithmetic shortfall to spread '
                        'over coming nights. Keeping a steady bedtime '
                        'matters more than banking extra hours. '
                        'Planning summary only, not medical advice.')}
    last=datetime.strptime(recent[-1]['date'],'%Y-%m-%d')
    def finish(nights):
        return (last+timedelta(days=nights)).strftime('%Y-%m-%d')
    horizons=[]
    for nights in (3,7,14):
        extra=debt/nights
        horizons.append({'nights':nights,
            'extra_hours_per_night':round(extra,2),
            'extra_minutes_per_night':round(extra*60),
            'total_extra_hours':debt,
            'within_one_hour_a_night':extra<=1.0,
            'finish_date':finish(nights)})
    paces=[]
    for pace in (0.5,1.0):
        # Ceiling division that stays exact on round debts.
        nights_needed=math.ceil(round(debt/pace,9))
        paces.append({'extra_hours_per_night':pace,
            'nights_needed':nights_needed,
            'total_extra_hours':round(nights_needed*pace,2),
            'finish_date':finish(nights_needed)})
    week_extra=horizons[1]['extra_hours_per_night']
    if week_extra<=0.5:
        verdict='Clears within a week at half an hour a night or less'
    elif week_extra<=1.0:
        verdict='Clears within a week, but needs up to an hour a night'
    elif horizons[2]['extra_hours_per_night']<=1.0:
        verdict='Needs about two weeks at a realistic pace'
    else:
        verdict='Too much for two weeks, steady nights matter more'
    note=(f'The logged shortfall is {debt} hours against the '
          f'{target} hour target. Spreading it evenly takes '
          f'{horizons[0]["extra_hours_per_night"]} extra hours a '
          f'night for 3 nights, {horizons[1]["extra_hours_per_night"]} '
          f'for 7 nights, or {horizons[2]["extra_hours_per_night"]} '
          'for 14 nights, counted from the night after the latest '
          'logged night. Extra sleep does not literally repay a '
          'shortfall hour for hour. Use this to pick a steadier '
          'earlier bedtime, not to chase one huge night. Planning '
          'summary only, not medical advice.')
    return {**base,'status':'debt','surplus_hours':0.0,
            'horizons':horizons,'paces':paces,'verdict':verdict,
            'note':note}

def analyze_log(rows,target_hours=9,window=7):
    """Summarize recent logged nights against a target.

    Debt is the net shortfall over the window: target times nights minus
    hours slept, so a long night offsets a short one. Consistency here is
    about how steady the duration is. Wake time regularity and social
    jetlag use the optional bed and wake times when they are logged.
    This is a planning summary, not a medical measure.
    """
    if not 4<=float(target_hours)<=12: raise ValueError('Target hours must be between 4 and 12.')
    if int(window)<1: raise ValueError('Window must be at least 1 night.')
    by_date={}
    for row in rows or []:
        datetime.strptime(row['date'],'%Y-%m-%d')  # raises on a bad date
        hours=float(row['hours'])
        if not 0<hours<=24: raise ValueError('Hours slept must be between 0 and 24.')
        bedtime,wake_time=row.get('bedtime'),row.get('wake_time')
        if bool(bedtime)!=bool(wake_time):
            raise ValueError('Log bedtime and wake time together, or neither.')
        if bedtime: _midpoint_minutes(bedtime,wake_time)  # validates both times
        by_date[row['date']]={'date':row['date'],'hours':hours,'rested':row.get('rested'),
                              'bedtime':bedtime,'wake_time':wake_time}
    ordered=[by_date[d] for d in sorted(by_date)]
    recent=ordered[-int(window):]
    if not recent:
        return {'nights':0,'target_hours':float(target_hours),'average_hours':0,'sleep_debt_hours':0,
                'nights_meeting_target':0,'percent_meeting_target':0,'duration_stdev_hours':0,
                'shortest_hours':None,'longest_hours':None,'consistency':'No nights logged yet',
                'suggested_extra_per_night':0,'trend_vs_previous_window':None,
                'rested':_rested_summary([]),'weekday_weekend':_weekday_weekend([]),
                'social_jetlag':_social_jetlag([]),'wake_regularity':_wake_regularity([]),
                'bedtime_regularity':_bedtime_regularity([]),
                'sleep_efficiency':_sleep_efficiency([]),'sleep_timing_drift':_sleep_timing_drift([]),
                'core_sleep_window':_core_sleep_window([]),
                'duration_distribution':_duration_distribution([],target_hours),
                'target_streaks':_target_streaks([],target_hours),
                'recovery_pattern':_recovery_pattern([],target_hours),
                'night_to_night_variability':_night_to_night_variability([]),
                'debt_repayment_plan':_debt_repayment_plan([],target_hours),
                'note':'Log a few nights to see debt and consistency.'}
    hours=[r['hours'] for r in recent]; n=len(hours); avg=sum(hours)/n
    debt=round(float(target_hours)*n-sum(hours),2)  # negative means a surplus
    meeting=sum(1 for h in hours if h>=float(target_hours))
    stdev=math.sqrt(sum((h-avg)**2 for h in hours)/n)
    consistency=('Very steady' if stdev<0.5 else 'Fairly steady' if stdev<1 else 'Varies a lot')
    previous=ordered[-2*int(window):-int(window)]
    trend=round(avg-sum(r['hours'] for r in previous)/len(previous),2) if previous else None
    # Spread a real shortfall over the next 3 nights, capped at 1 extra hour
    # a night so the suggestion stays realistic.
    extra=round(min(1.0,debt/3),2) if debt>0 else 0
    return {'nights':n,'target_hours':float(target_hours),'average_hours':round(avg,2),
      'sleep_debt_hours':debt,'nights_meeting_target':meeting,
      'percent_meeting_target':round(100*meeting/n),'duration_stdev_hours':round(stdev,2),
      'shortest_hours':min(hours),'longest_hours':max(hours),'consistency':consistency,
      'suggested_extra_per_night':extra,'trend_vs_previous_window':trend,
      'rested':_rested_summary(recent),'weekday_weekend':_weekday_weekend(recent),
      'social_jetlag':_social_jetlag(recent),'wake_regularity':_wake_regularity(recent),
      'bedtime_regularity':_bedtime_regularity(recent),
      'sleep_efficiency':_sleep_efficiency(recent),
      'sleep_timing_drift':_sleep_timing_drift(recent),
      'core_sleep_window':_core_sleep_window(recent),
      'duration_distribution':_duration_distribution(recent,target_hours),
      'target_streaks':_target_streaks(recent,target_hours),
      'recovery_pattern':_recovery_pattern(recent,target_hours),
      'night_to_night_variability':_night_to_night_variability(recent),
      'debt_repayment_plan':_debt_repayment_plan(recent,target_hours),
      'note':'Debt is a simple net shortfall against your target, not a medical measure. '
             'Steady duration matters, but how rested you feel is the real check.'}
def load_log(): return json.loads(LOG.read_text()) if LOG.exists() else []
@app.get('/')
def index(): return HTML
@app.post('/api/calculate')
def api():
    try: return jsonify(calculate(request.get_json(force=True)))
    except Exception as exc: return jsonify(error=str(exc)),400
@app.get('/api/log')
def get_log():
    rows=load_log(); avg=round(sum(r['hours'] for r in rows[-7:])/len(rows[-7:]),2) if rows else 0
    try: age=int(request.args.get('age',16))
    except ValueError: age=16
    target=9 if age<18 else 8
    return jsonify(rows=rows[-14:],average_7=avg,analysis=analyze_log(rows,target_hours=target))
@app.post('/api/log')
def add_log():
    data=request.get_json(force=True); rows=load_log()
    try:
        datetime.strptime(data['date'],'%Y-%m-%d')
        hours=float(data['hours']); rested=int(data.get('rested',3))
        if not 0<hours<=24: raise ValueError('Hours slept must be between 0 and 24.')
        if not 1<=rested<=5: raise ValueError('Rested score must be 1 to 5.')
        bedtime,wake_time=data.get('bedtime') or None,data.get('wake_time') or None
        if bool(bedtime)!=bool(wake_time):
            raise ValueError('Log bedtime and wake time together, or neither.')
        if bedtime: _midpoint_minutes(bedtime,wake_time)
    except (KeyError,TypeError,ValueError) as exc:
        return jsonify(error=str(exc)),400
    rows.append({'date':data['date'],'hours':hours,'rested':rested,
                 'bedtime':bedtime,'wake_time':wake_time})
    LOG.write_text(json.dumps(rows)); return get_log()
HTML=r'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sleep Calculator</title>
<style>body{font-family:Arial;background:#0c1220;color:#eef2ff;margin:0}main{max-width:1000px;margin:auto;padding:20px}.card{background:#16203a;border:1px solid #2c3d66;border-radius:14px;padding:16px;margin:14px 0}
input,select{padding:10px;border-radius:8px;border:1px solid #46609b;background:#0c1220;color:white;margin:4px}button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer;margin:4px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px}.big{font-size:34px;font-weight:800}.best{outline:3px solid #f5c518}.muted{color:#b9c6e8}</style>
<main><h1>Sleep Calculator</h1><p class="muted">Plan bedtime around full sleep cycles so you wake up feeling more rested.</p>
<section class="card"><h2>Plan tonight</h2>
<label>I know my <select id="mode"><option value="wake">wake up time</option><option value="bed">bedtime</option></select></label>
<label>Wake up <input id="wake" type="time" value="06:30"></label>
<label>Bedtime <input id="bed" type="time" value="22:30"></label>
<label>Age <input id="age" type="number" value="16"></label>
<label>Minutes to fall asleep <input id="latency" type="number" value="15"></label>
<button onclick="calculate()">Calculate</button></section>
<section class="card" id="results" style="display:none"><h2>Your options</h2><div class="cards" id="options"></div><div id="plan"></div></section>
<section class="card"><h2>Sleep log</h2><label>Date <input id="logDate" type="date"></label>
<label>Hours slept <input id="logHours" type="number" step="0.1" value="8.5"></label>
<label>Rested 1 to 5 <input id="logRested" type="number" min="1" max="5" value="4"></label>
<label>Bedtime (optional) <input id="logBed" type="time"></label>
<label>Wake time (optional) <input id="logWake" type="time"></label>
<button onclick="addLog()">Save night</button><div id="log"></div></section></main>
<script>const $=id=>document.getElementById(id);$('logDate').value=new Date().toISOString().slice(0,10);
async function calculate(){const body={mode:$('mode').value,wake_time:$('wake').value,bedtime:$('bed').value,age:+$('age').value,latency:+$('latency').value};
 const r=await fetch('/api/calculate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const data=await r.json();
 if(data.error)return alert(data.error);$('results').style.display='block';
 $('options').innerHTML=data.options.map(o=>`<div class="card ${o.cycles===data.recommended.cycles?'best':''}"><div class="big">${o.bedtime}</div>
 <p>Bedtime for ${o.sleep_hours} hours<br>${o.cycles} sleep cycles<br>Wake ${o.wake_time}<br><b>${o.label}</b></p></div>`).join('');
 $('plan').innerHTML=`<p><b>Recommended:</b> in bed by ${data.recommended.bedtime} for ${data.recommended.sleep_hours} hours.</p>
 <p>Wind down at ${data.wind_down}. Dim screens at ${data.screens_dim}. Avoid caffeine after ${data.caffeine_cutoff}.</p>
 ${data.nap_window?`<p>If you nap, the suggested window starts at <b>${data.nap_window.suggested_start}</b> and a nap should end by <b>${data.nap_window.latest_end}</b>. ${data.nap_window.options.map(o=>`${o.label} (${o.minutes} minutes): start by ${o.start_by}${o.fits_window?'':' (does not fit this window)'}.`).join(' ')}</p><p class="muted">${data.nap_window.note}</p>`:''}
 <p class="muted">${data.note}</p>`;}
async function loadLog(){const data=await(await fetch('/api/log?age='+$('age').value)).json();
 const a=data.analysis;
 $('log').innerHTML=data.rows.length?`<p>Last ${a.nights} nights average: <b>${a.average_hours} hours</b> against a ${a.target_hours} hour target.</p>
 <p>Sleep debt: <b>${a.sleep_debt_hours>0?a.sleep_debt_hours+' hours short':Math.abs(a.sleep_debt_hours)+' hours ahead'}</b>. Nights meeting target: ${a.nights_meeting_target} of ${a.nights} (${a.percent_meeting_target}%).</p>
 <p>Duration consistency: <b>${a.consistency}</b> (typical swing ${a.duration_stdev_hours} hours, shortest ${a.shortest_hours}, longest ${a.longest_hours}).${a.trend_vs_previous_window!==null?` Trend vs the window before: ${a.trend_vs_previous_window>=0?'+':''}${a.trend_vs_previous_window} hours a night.`:''}</p>
 ${a.suggested_extra_per_night?`<p>To catch up gently, add about <b>${a.suggested_extra_per_night} hours a night</b> for the next 3 nights.</p>`:''}
 ${a.rested&&a.rested.rated_nights?`<p>Rested scores: average <b>${a.rested.average_rested} of 5</b> over ${a.rested.rated_nights} rated nights.${a.rested.hours_difference!==null?` Nights rated 4 or 5 averaged <b>${a.rested.avg_hours_rested_well} hours</b>, nights rated 1 or 2 averaged <b>${a.rested.avg_hours_rested_poorly} hours</b>.`:''}</p><p class="muted">${a.rested.note}</p>`:''}
 ${a.social_jetlag&&a.social_jetlag.social_jetlag_hours!==null?`<p>Social jetlag: sleep midpoint <b>${a.social_jetlag.weekday_midpoint}</b> on weekday nights, <b>${a.social_jetlag.weekend_midpoint}</b> on weekend nights, a shift of <b>${a.social_jetlag.social_jetlag_hours} hours</b> (${a.social_jetlag.midpoint_shift_minutes} minutes).</p><p>What drives it: <b>${a.social_jetlag.shift_driver}</b>. Bedtime moves ${a.social_jetlag.bedtime_shift_minutes} minutes (${a.social_jetlag.weekday_bedtime} to ${a.social_jetlag.weekend_bedtime}) and wake time moves ${a.social_jetlag.wake_shift_minutes} minutes (${a.social_jetlag.weekday_wake_time} to ${a.social_jetlag.weekend_wake_time}), so time in bed averages ${a.social_jetlag.weekend_time_in_bed_hours} hours on weekend nights against ${a.social_jetlag.weekday_time_in_bed_hours} on weekday nights.</p><p class="muted">${a.social_jetlag.note} ${a.social_jetlag.driver_note}</p>`:`<p class="muted">${a.social_jetlag?a.social_jetlag.note:''}</p>`}
 ${a.wake_regularity&&a.wake_regularity.stdev_minutes!==null?`<p>Wake time regularity: <b>${a.wake_regularity.verdict}</b>. Typical wake up <b>${a.wake_regularity.typical_wake_time}</b>, typical swing about <b>${Math.round(a.wake_regularity.stdev_minutes)} minutes</b>, earliest ${a.wake_regularity.earliest_wake_time} to latest ${a.wake_regularity.latest_wake_time} (${a.wake_regularity.spread_minutes} minute spread over ${a.wake_regularity.timed_nights} timed nights).</p><p class="muted">${a.wake_regularity.note}</p>`:`<p class="muted">${a.wake_regularity?a.wake_regularity.note:''}</p>`}
 ${a.bedtime_regularity&&a.bedtime_regularity.stdev_minutes!==null?`<p>Bedtime regularity: <b>${a.bedtime_regularity.verdict}</b>. Typical bedtime <b>${a.bedtime_regularity.typical_bedtime}</b>, typical swing about <b>${Math.round(a.bedtime_regularity.stdev_minutes)} minutes</b>, earliest ${a.bedtime_regularity.earliest_bedtime} to latest ${a.bedtime_regularity.latest_bedtime} (${a.bedtime_regularity.spread_minutes} minute spread over ${a.bedtime_regularity.timed_nights} timed nights).</p><p class="muted">${a.bedtime_regularity.note}</p>`:`<p class="muted">${a.bedtime_regularity?a.bedtime_regularity.note:''}</p>`}
 ${a.sleep_efficiency&&a.sleep_efficiency.efficiency_percent!==null?`<p>Sleep efficiency: <b>${a.sleep_efficiency.efficiency_percent}%</b> of time in bed asleep (${a.sleep_efficiency.avg_hours_asleep} of ${a.sleep_efficiency.avg_time_in_bed_hours} hours, about ${a.sleep_efficiency.avg_awake_in_bed_minutes} minutes awake in bed a night over ${a.sleep_efficiency.timed_nights} timed nights). ${a.sleep_efficiency.verdict}.</p><p class="muted">${a.sleep_efficiency.note}</p>`:`<p class="muted">${a.sleep_efficiency?a.sleep_efficiency.note:''}</p>`}
 ${a.sleep_timing_drift&&a.sleep_timing_drift.drift_minutes_per_day!==null?`<p>Sleep timing drift: <b>${a.sleep_timing_drift.verdict}</b>, about <b>${Math.abs(a.sleep_timing_drift.drift_minutes_per_day)} minutes a day</b> over ${a.sleep_timing_drift.span_days} days (latest midpoint ${a.sleep_timing_drift.latest_midpoint}, trend extended a week sits near ${a.sleep_timing_drift.projected_midpoint_in_7_days}).</p><p class="muted">${a.sleep_timing_drift.note}</p>`:`<p class="muted">${a.sleep_timing_drift?a.sleep_timing_drift.note:''}</p>`}
 ${a.core_sleep_window&&a.core_sleep_window.core_minutes?`<p>Core sleep window: <b>${a.core_sleep_window.verdict}</b>. Every timed night shares <b>${a.core_sleep_window.core_start} to ${a.core_sleep_window.core_end}</b>, about <b>${a.core_sleep_window.core_hours} hours</b> (${a.core_sleep_window.percent_of_average}% of the average ${a.core_sleep_window.average_window_hours} hour window over ${a.core_sleep_window.timed_nights} timed nights).</p><p class="muted">${a.core_sleep_window.note}</p>`:`<p class="muted">${a.core_sleep_window?a.core_sleep_window.note:''}</p>`}
 ${a.duration_distribution&&a.duration_distribution.median_hours!==null?`<p>Sleep duration distribution: <b>${a.duration_distribution.verdict}</b>. Median night <b>${a.duration_distribution.median_hours} hours</b>, middle half from <b>${a.duration_distribution.q1_hours} to ${a.duration_distribution.q3_hours} hours</b> over ${a.duration_distribution.nights} nights. ${a.duration_distribution.bands.map(b=>`${b.label}: ${b.nights} (${b.percent}%)`).join(', ')}.</p><p class="muted">${a.duration_distribution.note}</p>`:`<p class="muted">${a.duration_distribution?a.duration_distribution.note:''}</p>`}
 ${a.target_streaks&&a.target_streaks.longest_meeting_streak!==null?`<p>Target streaks: <b>${a.target_streaks.verdict}</b>. Longest run meeting the ${a.target_streaks.target_hours} hour target is <b>${a.target_streaks.longest_meeting_streak} night(s)</b>${a.target_streaks.longest_meeting_start?` (${a.target_streaks.longest_meeting_start} to ${a.target_streaks.longest_meeting_end})`:''}, longest run under it is <b>${a.target_streaks.longest_under_streak} night(s)</b>${a.target_streaks.longest_under_start?` (${a.target_streaks.longest_under_start} to ${a.target_streaks.longest_under_end})`:''}, and the latest night ends a <b>${a.target_streaks.current_streak_nights} night ${a.target_streaks.current_streak_type} streak</b> from ${a.target_streaks.current_streak_start}.</p><p class="muted">${a.target_streaks.note}</p>`:`<p class="muted">${a.target_streaks?a.target_streaks.note:''}</p>`}
 ${a.recovery_pattern&&a.recovery_pattern.verdict?`<p>Recovery pattern: <b>${a.recovery_pattern.verdict}</b>. After a night under the ${a.recovery_pattern.target_hours} hour target (${a.recovery_pattern.after_under.pairs} pairs), the next night averaged <b>${a.recovery_pattern.after_under.avg_next_hours} hours</b> (${a.recovery_pattern.after_under.avg_change_hours>=0?'+':''}${a.recovery_pattern.after_under.avg_change_hours} hours against the short night, meeting the target ${a.recovery_pattern.after_under.next_meeting_percent}% of the time). After a night meeting the target (${a.recovery_pattern.after_meeting.pairs} pairs), the next night averaged <b>${a.recovery_pattern.after_meeting.avg_next_hours} hours</b>, a difference of ${a.recovery_pattern.next_night_difference_hours} hours.</p><p class="muted">${a.recovery_pattern.note}</p>`:`<p class="muted">${a.recovery_pattern?a.recovery_pattern.note:''}</p>`}
 ${a.night_to_night_variability&&a.night_to_night_variability.verdict?`<p>Night to night variability: <b>${a.night_to_night_variability.verdict}</b>. Duration changes by <b>${a.night_to_night_variability.mean_absolute_change_hours} hours on average</b> between back to back nights (median ${a.night_to_night_variability.median_absolute_change_hours} hours, ${a.night_to_night_variability.consecutive_pairs} pairs), changing by an hour or more ${a.night_to_night_variability.percent_changing_an_hour_or_more}% of the time and staying within half an hour ${a.night_to_night_variability.percent_within_half_hour}% of the time. Biggest jump up: <b>${a.night_to_night_variability.largest_increase.from_hours} to ${a.night_to_night_variability.largest_increase.to_hours} hours</b> (${a.night_to_night_variability.largest_increase.from_date} to ${a.night_to_night_variability.largest_increase.to_date}). Biggest drop: <b>${a.night_to_night_variability.largest_decrease.from_hours} to ${a.night_to_night_variability.largest_decrease.to_hours} hours</b> (${a.night_to_night_variability.largest_decrease.from_date} to ${a.night_to_night_variability.largest_decrease.to_date}).</p><p class="muted">${a.night_to_night_variability.note}</p>`:`<p class="muted">${a.night_to_night_variability?a.night_to_night_variability.note:''}</p>`}
 ${a.debt_repayment_plan&&a.debt_repayment_plan.verdict?`<p>Sleep debt repayment plan: <b>${a.debt_repayment_plan.verdict}</b>.${a.debt_repayment_plan.status==='debt'?` Clearing the <b>${a.debt_repayment_plan.sleep_debt_hours} hour</b> shortfall evenly takes ${a.debt_repayment_plan.horizons.map(h=>`<b>${h.extra_hours_per_night} extra hours a night for ${h.nights} nights</b> (about ${h.extra_minutes_per_night} minutes, done by ${h.finish_date})`).join(', or ')}. At a steady pace instead: ${a.debt_repayment_plan.paces.map(p=>`${p.extra_hours_per_night} extra hours a night needs <b>${p.nights_needed} nights</b>, done by ${p.finish_date}`).join('; ')}.`:` Logged nights are ${a.debt_repayment_plan.surplus_hours} hours ahead of the target in total.`}</p><p class="muted">${a.debt_repayment_plan.note}</p>`:`<p class="muted">${a.debt_repayment_plan?a.debt_repayment_plan.note:''}</p>`}
 <p class="muted">${a.note}</p>`+data.rows.slice().reverse().map(r=>`<p>${r.date}: ${r.hours} hours, rested ${r.rested}/5${r.bedtime?`, ${r.bedtime} to ${r.wake_time}`:''}</p>`).join(''):'<p class="muted">No nights logged yet.</p>';}
async function addLog(){await fetch('/api/log',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({date:$('logDate').value,hours:+$('logHours').value,rested:+$('logRested').value,bedtime:$('logBed').value||null,wake_time:$('logWake').value||null})});loadLog();}
calculate();loadLog();</script>'''
if __name__=='__main__': app.run(host='127.0.0.1',port=5004)
