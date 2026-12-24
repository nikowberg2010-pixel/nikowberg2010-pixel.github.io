"""Muscle Macro Planner. Run python app.py, open http://127.0.0.1:5005

Estimates maintenance calories with Mifflin St Jeor and activity level,
then adds a modest surplus for lean muscle gain. This is a planning
estimate, not medical advice. Adjust from weekly weight trends.
"""
import csv, io, json, time, uuid
from datetime import datetime
from pathlib import Path
from flask import Flask, jsonify, request, send_file
app=Flask(__name__); DATA=Path(__file__).resolve().parent/'data'; DATA.mkdir(exist_ok=True)
ACTIVITY={'sedentary':1.35,'light':1.5,'moderate':1.65,'athlete':1.8,'very_active':1.95}

def trend_adjustment(weigh_ins,planned_rate_lb_week,current_calories=None):
    """Compare a weigh in trend with the planned rate and suggest a calorie change.

    Uses a least squares slope through every weigh in, which smooths out
    day to day water weight swings better than first minus last. Needs at
    least 3 weigh ins spanning 14 days before it will suggest a change.
    The suggestion is capped at 300 calories a day and rounded to the
    nearest 50, so one odd week cannot swing the plan wildly. This is a
    planning estimate, not medical advice.
    """
    planned=float(planned_rate_lb_week)
    points={}
    for row in weigh_ins or []:
        day=datetime.strptime(row['date'],'%Y-%m-%d').date()  # raises on a bad date
        weight=float(row['weight_lb'])
        if not 80<=weight<=400: raise ValueError('Weigh in weight must be between 80 and 400 lb.')
        points[day]=weight
    ordered=sorted(points.items())
    base={'planned_rate_lb_week':round(planned,2),'weigh_ins':len(ordered),
          'note':'Planning estimate only, not medical advice. Judge the trend over weeks, not single weigh ins.'}
    if len(ordered)<3 or (ordered[-1][0]-ordered[0][0]).days<14:
        return {**base,'status':'insufficient_data','actual_rate_lb_week':None,
                'span_days':(ordered[-1][0]-ordered[0][0]).days if len(ordered)>1 else 0,
                'calorie_adjustment':0,'suggested_calories':current_calories,
                'message':'Log at least 3 weigh ins spanning 14 days or more before adjusting calories.'}
    xs=[(d-ordered[0][0]).days/7 for d,_ in ordered]; ys=[w for _,w in ordered]
    mx=sum(xs)/len(xs); my=sum(ys)/len(ys)
    slope=sum((x-mx)*(y-my) for x,y in zip(xs,ys))/sum((x-mx)**2 for x in xs)
    gap=planned-slope  # lb per week still needed; sign works for gains and cuts
    if abs(gap)<=0.15:
        status,adjustment='on_track',0
        message='Trend is close to plan. Keep calories where they are.'
    else:
        status='too_slow' if abs(slope)<abs(planned) or (slope>0)!=(planned>0) else 'too_fast'
        adjustment=int(round(max(-300,min(300,gap*3500/7))/50)*50)
        direction='Add' if adjustment>0 else 'Remove'
        message=f'Trend is {status.replace("_"," ")}. {direction} about {abs(adjustment)} calories a day and recheck in 2 weeks.'
    return {**base,'status':status,'actual_rate_lb_week':round(slope,2),
            'span_days':(ordered[-1][0]-ordered[0][0]).days,
            'calorie_adjustment':adjustment,
            'suggested_calories':(current_calories+adjustment) if current_calories else None,
            'message':message}

def plan(data):
    sex=data.get('sex','male'); age=float(data['age']); weight_lb=float(data['weight_lb'])
    target_lb=float(data.get('target_lb',weight_lb+15)); height_in=float(data['height_in'])
    if sex not in ('male','female'): raise ValueError('Sex must be male or female, the equation differs.')
    if data.get('activity','athlete') not in ACTIVITY: raise ValueError('Unknown activity level.')
    activity=ACTIVITY[data.get('activity','athlete')]
    gain_rate=float(data.get('gain_rate_lb_week',0.35)); meals=int(data.get('meals',4))
    if not (80<=weight_lb<=400 and 80<=target_lb<=400 and 48<=height_in<=84 and 10<=age<=80): raise ValueError('Check age, weight, target weight and height.')
    if not 1<=meals<=8: raise ValueError('Meals per day must be between 1 and 8.')
    try: training_days=int(data.get('training_days_per_week',5))
    except (TypeError,ValueError): raise ValueError('Training days per week must be a whole number from 0 to 7.')
    if training_days!=data.get('training_days_per_week',5) or not 0<=training_days<=7:
        raise ValueError('Training days per week must be a whole number from 0 to 7.')
    # Keep the surplus sensible, especially for a teenager.
    gain_rate=max(0.1,min(gain_rate,0.75))
    kg=weight_lb*0.453592; cm=height_in*2.54
    bmr=10*kg+6.25*cm-5*age+(5 if sex=='male' else -161)
    maintenance=bmr*activity
    # A target below current weight is a cut, not a gain: deficit, not surplus.
    losing=target_lb<weight_lb
    surplus=(-0.5 if losing else gain_rate)*3500/7 if target_lb!=weight_lb else 0
    calories=int(round((maintenance+surplus)/10)*10)
    protein_g=int(round(max(weight_lb*0.85,min(target_lb,weight_lb+20)*0.9)))
    fat_g=int(round(max(weight_lb*0.35,calories*0.25/9)))
    carb_g=int(round(max(0,calories-protein_g*4-fat_g*9)/4))
    actual_calories=protein_g*4+fat_g*9+carb_g*4
    gain=target_lb-weight_lb; weeks=abs(gain)/(0.5 if losing else gain_rate) if gain else 0
    planned_rate=(-0.5 if losing else gain_rate) if gain else 0
    trend=trend_adjustment(data['weigh_ins'],planned_rate,actual_calories) if data.get('weigh_ins') else None
    # Training day and rest day targets that keep the same weekly average.
    # Protein and fat stay put every day, carbs absorb the difference, so
    # harder days get more fuel without changing the weekly plan. The gap
    # between the two days is 400 calories, split around the daily target
    # in proportion to how many of each day the week holds.
    spread=400
    if 0<training_days<7:
        training_calories=int(round((actual_calories+spread*(7-training_days)/7)/10)*10)
        rest_calories=int(round((actual_calories-spread*training_days/7)/10)*10)
    else:
        training_calories=rest_calories=actual_calories
    def day_targets(day_calories):
        return {'calories':day_calories,'protein_g':protein_g,'fat_g':fat_g,
                'carbs_g':int(round(max(0,day_calories-protein_g*4-fat_g*9)/4))}
    weekly_average=round((training_calories*training_days+rest_calories*(7-training_days))/7)
    # Fiber and water, the two targets a macro plan usually forgets.
    # Fiber uses the common general guidance of about 14 grams per 1000
    # calories, so it scales with the plan instead of being one fixed
    # number for everyone. Water uses a 30 to 40 ml per kg body weight
    # range with the middle as a starting point, plus about 500 ml on
    # training days. Food also contains water, and thirst, heat and
    # sweat rate move the real need a lot, so this is general guidance
    # to start from, not medical advice and not an amount to force down.
    fiber_g=int(round(actual_calories*14/1000))
    water_ml=int(round(kg*35/50)*50)
    fiber_water={
        'fiber_g':fiber_g,
        'fiber_per_meal_g':round(fiber_g/meals,1),
        'water_ml':water_ml,
        'water_liters':round(water_ml/1000,2),
        'water_cups':round(water_ml/237,1),
        'water_range_ml':[int(round(kg*30/50)*50),int(round(kg*40/50)*50)],
        'training_day_water_ml':water_ml+500,
        'note':('General guidance only, not medical advice. Fiber is about '
                '14 grams per 1000 calories. Water is the middle of a 30 to '
                '40 ml per kg range, plus about 500 ml on training days. '
                'Food contains water too, so drink to thirst and adjust '
                'for heat and how much you sweat.')}
    # Macros per kg of current body weight, the units most nutrition
    # guidance uses, so the plan can be compared with that guidance
    # directly instead of converting from grams per lb in your head.
    # Protein is shown against a general 1.6 to 2.2 g per kg range
    # often used for people training to build muscle. It is general
    # information only, not medical advice and not a prescription:
    # the right amount varies with age, training, total calories and
    # health, and more than the range is not automatically better.
    protein_per_kg=protein_g/kg
    if protein_per_kg<1.6: protein_position='below'
    elif protein_per_kg>2.2: protein_position='above'
    else: protein_position='within'
    macros_per_kg={
        'body_weight_kg':round(kg,1),
        'protein_g_per_kg':round(protein_per_kg,2),
        'carbs_g_per_kg':round(carb_g/kg,2),
        'fat_g_per_kg':round(fat_g/kg,2),
        'protein_guidance_range_g_per_kg':[1.6,2.2],
        'protein_position':protein_position,
        'note':('General information only, not medical advice. Protein is '
                f'{protein_position} the general 1.6 to 2.2 g per kg range '
                'often used for people training to build muscle. The right '
                'amount varies with age, training, total calories and '
                'health, so treat the range as a comparison point, not a '
                'prescription.')}
    # Calorie split percent by macro, with a reconciliation sanity check.
    # Grams are converted with the general 4, 4 and 9 kcal per gram
    # factors for protein, carbs and fat. Those factors are rounded
    # averages, so the split is approximate, but the arithmetic should
    # still reconcile: the three macro calorie amounts must add up to the
    # reported daily calories exactly, and the percents must add to 100
    # within rounding. The check also shows how far the reported total
    # sits from the pre rounding calorie target, so a rounding gap is
    # visible instead of hidden. Planning summary only, not medical
    # advice.
    macro_kcal={'protein':protein_g*4,'carbs':carb_g*4,'fat':fat_g*9}
    macro_percent={k:round(100*v/actual_calories,1) if actual_calories else 0.0
                   for k,v in macro_kcal.items()}
    percent_sum=round(sum(macro_percent.values()),1)
    calorie_split={
        'protein_kcal':macro_kcal['protein'],'carbs_kcal':macro_kcal['carbs'],
        'fat_kcal':macro_kcal['fat'],
        'protein_percent':macro_percent['protein'],
        'carbs_percent':macro_percent['carbs'],
        'fat_percent':macro_percent['fat'],
        'percent_sum':percent_sum,
        'macro_kcal_total':sum(macro_kcal.values()),
        'reported_calories':actual_calories,
        'planned_calories_before_rounding':calories,
        'rounding_difference_kcal':actual_calories-calories,
        'reconciles':(sum(macro_kcal.values())==actual_calories
                      and abs(percent_sum-100)<=0.2),
        'note':('Planning summary only, not medical advice. Percents use '
                'the general 4, 4 and 9 kcal per gram factors for protein, '
                'carbs and fat, which are rounded averages, so the split '
                'is approximate. The sanity check confirms the macro '
                'calories add up to the reported daily total and the '
                'percents add to 100 within rounding.')}
    # Meal by meal split template. A flat per meal average ignores that
    # dinner is usually bigger than a snack, so carbs and fat follow a
    # meal size template for the chosen meal count. Protein is split
    # evenly instead, on purpose, so every meal stays near the per meal
    # protein target checked above rather than the snack getting almost
    # none. Grams are allocated by largest remainder, so each macro
    # across meals adds up to the daily total exactly, and meal
    # calories are derived from those grams with the 4, 4 and 9 factors
    # so they also add up to the reported daily calories exactly. The
    # template is a starting point to adjust to schedule and appetite,
    # general information only, not medical advice.
    meal_templates={1:[100],2:[45,55],3:[30,35,35],4:[25,30,30,15],
                    5:[20,25,25,15,15],6:[18,22,22,14,14,10],
                    7:[16,20,20,12,12,10,10],8:[14,18,18,12,12,10,8,8]}
    weights=meal_templates[meals]
    def allocate_grams(total_grams,shares):
        raw=[total_grams*s/100 for s in shares]
        out=[int(v) for v in raw]; left=total_grams-sum(out)
        for i in sorted(range(len(shares)),key=lambda i:raw[i]-out[i],reverse=True)[:left]:
            out[i]+=1
        return out
    meal_protein=allocate_grams(protein_g,[100/meals]*meals)
    meal_carbs=allocate_grams(carb_g,weights)
    meal_fat=allocate_grams(fat_g,weights)
    # Per meal protein target check, meal by meal instead of only
    # on the daily average. The target is the same rough general
    # 0.4 g per kg of body weight per meal used in the protein
    # distribution check, kept to a tenth of a gram here so the
    # gap for each meal is exact against the grams allocated.
    # Protein is split evenly, so the gaps are near identical, and
    # that is the point: when the chosen meal count spreads the
    # daily protein too thin, every meal misses together and the
    # extra protein needed for every meal to hit the target is
    # just the shortfall against the daily total. It is a general
    # comparison point, not a requirement for every meal, and the
    # daily total matters more. General information only, not
    # medical advice.
    protein_target_exact=0.4*kg
    # Leucine estimate per meal. Leucine is one amino acid in protein,
    # and its share depends on the food: roughly 8 percent of protein
    # is a common rough figure for mixed animal protein sources, with
    # many plant sources lower and whey higher. The plan does not know
    # what foods will be eaten, so this assumes 8 percent and also
    # shows a 6.5 to 10 percent range for the smallest meal to make
    # the source uncertainty visible. About 2.5 g of leucine a meal is
    # a commonly cited general reference point from adult muscle
    # protein research, not a requirement and not a target proven for
    # teenagers. General information only, not medical advice, and
    # the daily protein total and overall diet matter more.
    leucine_fraction=0.08
    leucine_reference_g=2.5
    meal_rows=[]
    for i in range(meals):
        meal_kcal=meal_protein[i]*4+meal_carbs[i]*4+meal_fat[i]*9
        meal_rows.append({'meal':i+1,'template_share_percent':weights[i],
                          'protein_g':meal_protein[i],'carbs_g':meal_carbs[i],
                          'fat_g':meal_fat[i],'calories':meal_kcal,
                          'protein_target_g':round(protein_target_exact,1),
                          'protein_gap_g':round(
                              meal_protein[i]-protein_target_exact,1),
                          'meets_protein_target':(
                              meal_protein[i]>=protein_target_exact),
                          'leucine_estimate_g':round(
                              meal_protein[i]*leucine_fraction,2),
                          'calorie_share_percent':(round(100*meal_kcal/actual_calories,1)
                                                   if actual_calories else 0.0)})
    meals_meeting=sum(1 for r in meal_rows if r['meets_protein_target'])
    extra_protein_needed=round(sum(
        max(0.0,protein_target_exact-r['protein_g']) for r in meal_rows),1)
    meal_protein_check={
      'target_per_meal_g':round(protein_target_exact,1),
      'target_g_per_kg':0.4,'meals_planned':meals,
      'meals_meeting_target':meals_meeting,
      'all_meals_meet_target':meals_meeting==meals,
      'smallest_meal_protein_g':min(meal_protein),
      'largest_meal_protein_g':max(meal_protein),
      'extra_protein_needed_g':extra_protein_needed,
      'daily_protein_g':protein_g,
      'protein_for_all_meals_g':round(protein_target_exact*meals,1),
      'note':('General information only, not medical advice. Each '
              'meal is checked against a rough general target of '
              'about 0.4 g of protein per kg of body weight per '
              'meal. '
              +('Every meal in this split meets that target.'
                if meals_meeting==meals else
                f'{meals_meeting} of {meals} meals meet that target. '
                'Protein is split evenly, so adding meals spreads '
                'the same daily protein thinner, and the extra '
                'protein shown is what every meal hitting the '
                'target would take on top of the daily total. '
                'Fewer, bigger protein meals reach it without '
                'changing the daily total.')
              +' The target is a comparison point, not a '
              'requirement for every meal, and the daily protein '
              'total matters more than any single meal.')}
    leucine_meals_meeting=sum(
        1 for r in meal_rows
        if r['leucine_estimate_g']>=leucine_reference_g)
    smallest_meal_protein=min(meal_protein)
    leucine_estimate={
      'assumed_leucine_percent_of_protein':8.0,
      'reference_per_meal_g':leucine_reference_g,
      'protein_needed_for_reference_g':round(
          leucine_reference_g/leucine_fraction,2),
      'daily_leucine_estimate_g':round(protein_g*leucine_fraction,2),
      'average_per_meal_g':round(
          protein_g/meals*leucine_fraction,2),
      'smallest_meal_g':round(smallest_meal_protein*leucine_fraction,2),
      'largest_meal_g':round(max(meal_protein)*leucine_fraction,2),
      'smallest_meal_range_g':[round(smallest_meal_protein*0.065,2),
                               round(smallest_meal_protein*0.10,2)],
      'assumed_range_percent_of_protein':[6.5,10.0],
      'meals_at_or_above_reference':leucine_meals_meeting,
      'meals_planned':meals,
      'note':('General information only, not medical advice. This '
              'assumes leucine is about 8 percent of protein, a rough '
              'figure for mixed animal protein sources. The real '
              'amount depends on the foods eaten, many plant sources '
              'run lower and whey runs higher, so the smallest meal '
              'is also shown across a 6.5 to 10 percent range. About '
              '2.5 g a meal is a commonly cited general reference '
              'point from adult research, not a requirement and not '
              'a target proven for teenagers. '
              +('At the 8 percent assumption every meal reaches '
                'that reference point.'
                if leucine_meals_meeting==meals else
                f'At the 8 percent assumption '
                f'{leucine_meals_meeting} of {meals} meals reach '
                'that reference point, because more meals spread '
                'the same daily protein thinner.')
              +' The daily protein total and the overall diet '
              'matter more than chasing leucine at one meal.')}
    meal_split={'meals':meal_rows,'meals_planned':meals,
      'totals':{'protein_g':sum(meal_protein),'carbs_g':sum(meal_carbs),
                'fat_g':sum(meal_fat),
                'calories':sum(r['calories'] for r in meal_rows)},
      'reconciles':(sum(meal_protein)==protein_g and sum(meal_carbs)==carb_g
                    and sum(meal_fat)==fat_g
                    and sum(r['calories'] for r in meal_rows)==actual_calories),
      'note':('General information only, not medical advice. Carbs and '
              'fat follow a meal size template so bigger meals get more '
              'fuel, while protein is split evenly so each meal stays '
              'near the per meal protein target. Grams add up to the '
              'daily totals exactly. Adjust the split to your schedule '
              'and appetite, the daily totals matter more than the '
              'exact template.')}
    # Dynamic projection: maintenance is not fixed while weight changes.
    # The weeks to target above assumes the planned rate holds, which is
    # only true if calories are adjusted as maintenance moves. This
    # shows both sides honestly. Milestones every 5 lb give the
    # maintenance at that weight and the calories that would keep the
    # planned rate there. A week by week simulation at today's fixed
    # calories shows how the rate slows as the surplus (or deficit)
    # shrinks, the weight after 12 weeks, and the equilibrium weight
    # where maintenance would equal today's calories and progress would
    # stall. Everything rests on the same rough 3500 kcal per lb and
    # Mifflin St Jeor estimates, activity and body composition change
    # in real life, and a growing teenager is not a closed system, so
    # this is general information for planning check ins, not medical
    # advice and not a promise about the calendar.
    sex_const=5 if sex=='male' else -161
    def maintenance_at(w_lb):
        return (10*w_lb*0.453592+6.25*cm-5*age+sex_const)*activity
    milestones=[]
    if gain:
        step=5 if gain>0 else -5
        marks=[]; mark=weight_lb+step
        while (mark<target_lb) if gain>0 else (mark>target_lb):
            marks.append(mark); mark+=step
        marks.append(target_lb)
        for w in marks:
            keep=int(round((maintenance_at(w)+surplus)/10)*10)
            milestones.append({'weight_lb':round(w,1),
                'maintenance_calories':round(maintenance_at(w)),
                'calories_to_keep_rate':keep,
                'change_from_current_plan':keep-actual_calories})
    fixed_weeks=None; weight_12=None; equilibrium_lb=None
    if gain:
        equilibrium_lb=round(((actual_calories/activity-6.25*cm+5*age-sex_const)
                              /10)/0.453592,1)
        sim_w=weight_lb; reached=False
        for week in range(1,521):
            rate=(actual_calories-maintenance_at(sim_w))*7/3500
            if (gain>0 and rate<=0.005) or (gain<0 and rate>=-0.005):
                break  # stalled at or before equilibrium, target not reached
            sim_w+=rate
            if week==12: weight_12=round(sim_w,1)
            if (gain>0 and sim_w>=target_lb) or (gain<0 and sim_w<=target_lb):
                fixed_weeks=week; reached=True; break
        if weight_12 is None: weight_12=round(sim_w,1)
        if not reached: fixed_weeks=None
    dynamic_projection={
        'milestones':milestones,
        'linear_weeks_to_target':round(weeks,1),
        'fixed_calorie_weeks_to_target':fixed_weeks,
        'weight_after_12_weeks_fixed_calories':weight_12,
        'equilibrium_weight_lb':equilibrium_lb,
        'note':('General information only, not medical advice. '
                'Maintenance moves as weight changes, so the planned '
                'rate only holds if calories are adjusted along the '
                'way. At today\'s fixed calories the rate slows as the '
                'gap to maintenance shrinks, and progress would stall '
                'near the equilibrium weight. The simulation uses the '
                'same rough 3500 kcal per lb estimate, so use the '
                'milestones as check in points and judge by weigh in '
                'trends, not by the calendar.')}
    # Rate of change verdict. A lb per week number means different
    # things at different body weights, so the planned rate is also
    # shown as a percent of body weight per week and judged against a
    # general sensible range: about 0.25 to 0.5 percent of body
    # weight per week for gaining, where slower usually means a
    # leaner gain and faster usually means more fat along with the
    # muscle. For a cut the comparison range is about 0.5 to 1
    # percent per week, and slower than that is a deliberate, easier
    # pace, not a failure. The percent shrinks as weight rises at the
    # same lb per week, so the rate at target weight is shown too.
    # General information only, not medical advice: age, training
    # history and health all move what is sensible, and a growing
    # teenager is also gaining from growth itself.
    rate_pct=abs(planned_rate)/weight_lb*100 if planned_rate else 0.0
    if not gain:
        rate_verdict='No change planned'
        rate_position=None
        sensible_range=None
        rate_note=('Target weight equals current weight, so there is no '
                   'rate to judge. General information only, not medical advice.')
    elif losing:
        sensible_range=[round(0.005*weight_lb,2),round(0.01*weight_lb,2)]
        if rate_pct<0.5:
            rate_verdict='Slower than the general cut range'
            rate_position='below'
        elif rate_pct<=1.0:
            rate_verdict='Within the general cut range'
            rate_position='within'
        else:
            rate_verdict='Faster than the general cut range'
            rate_position='above'
        rate_note=('General information only, not medical advice. A cut of '
                   'about 0.5 to 1 percent of body weight per week is a '
                   'commonly cited general range. Slower than that is '
                   'usually easier to sustain and to keep muscle through, '
                   'faster usually costs more muscle and energy.')
    else:
        sensible_range=[round(0.0025*weight_lb,2),round(0.005*weight_lb,2)]
        if rate_pct<0.15:
            rate_verdict='Very slow gain'
            rate_position='below'
        elif rate_pct<0.25:
            rate_verdict='Slow and lean gain'
            rate_position='below'
        elif rate_pct<=0.5:
            rate_verdict='Within the sensible gain range'
            rate_position='within'
        else:
            rate_verdict='Fast gain'
            rate_position='above'
        rate_note=('General information only, not medical advice. About '
                   '0.25 to 0.5 percent of body weight per week is a '
                   'commonly cited general range for gaining. Slower '
                   'usually means a leaner gain, faster usually means '
                   'more fat gained along with the muscle.')
    if age<18 and gain:
        rate_note+=(' Under 18, normal growth adds weight on its own, so '
                    'judge the trend with a doctor or coach rather than '
                    'chasing the scale alone.')
    rate_assessment={
        'planned_rate_lb_week':round(planned_rate,2),
        'planned_rate_lb_month':round(planned_rate*4.345,2),
        'percent_body_weight_per_week':round(rate_pct,3),
        'percent_at_target_weight':(round(abs(planned_rate)/target_lb*100,3)
                                    if planned_rate else 0.0),
        'sensible_range_lb_week':sensible_range,
        'position':rate_position,'verdict':rate_verdict,
        'implied_daily_calorie_change':round(surplus),
        'note':rate_note}
    # Activity level sensitivity. The activity multiplier is the
    # roughest input in the whole plan, and picking one level too
    # high or low moves maintenance by hundreds of calories, far
    # more than rounding does. This prices the same plan at every
    # activity level so the size of that guess is visible: same
    # surplus or deficit, protein and fat held fixed, carbs absorb
    # the difference. The one step swing is the honest uncertainty
    # band around the chosen level, and it is why weigh in trends
    # beat any multiplier. General information only, not medical
    # advice.
    chosen_activity=data.get('activity','athlete')
    activity_levels=[]
    for name,multiplier in ACTIVITY.items():
        level_maintenance=bmr*multiplier
        level_target=int(round((level_maintenance+surplus)/10)*10)
        level_carbs=int(round(max(0,level_target-protein_g*4-fat_g*9)/4))
        level_calories=protein_g*4+fat_g*9+level_carbs*4
        activity_levels.append({
            'activity':name,'multiplier':multiplier,
            'maintenance_calories':round(level_maintenance),
            'calories':level_calories,'carbs_g':level_carbs,
            'delta_vs_current_plan':level_calories-actual_calories,
            'is_chosen':name==chosen_activity})
    chosen_index=list(ACTIVITY).index(chosen_activity)
    one_step_down=(activity_levels[chosen_index-1]
                   if chosen_index>0 else None)
    one_step_up=(activity_levels[chosen_index+1]
                 if chosen_index<len(activity_levels)-1 else None)
    adjacent=[level for level in (one_step_down,one_step_up) if level]
    activity_sensitivity={
        'chosen_activity':chosen_activity,
        'levels':activity_levels,
        'one_step_down':one_step_down,'one_step_up':one_step_up,
        'one_step_swing_calories':max(
            abs(level['delta_vs_current_plan']) for level in adjacent),
        'note':('General information only, not medical advice. The '
                'activity multiplier is a rough estimate, so the same '
                'plan is priced at every level with protein and fat '
                'held fixed and carbs absorbing the difference. If '
                'the one step swing is large, trust weigh in trends '
                'over the multiplier and adjust from what actually '
                'happens.')}
    # Weekly grocery scale readout. Daily grams are hard to picture at
    # the store, so the plan is also shown as one week of food. The
    # weekly totals are exactly 7 times the reported daily calories
    # and rounded grams, so they reconcile with the daily plan by
    # construction. The training day and rest day split keeps the
    # same weekly average within rounding, so it does not change the
    # weekly grocery total. The food equivalents are rough scale
    # illustrations only, using round label style assumptions: cooked
    # chicken breast at about 31 g protein per 100 g, dry rice at
    # about 80 g carbs per 100 g, and olive oil at about 14 g fat per
    # tablespoon. They answer "how much food is this, roughly" if one
    # food supplied a whole macro, which is not a shopping list and
    # not a suggestion to eat that way. Real foods vary, labels vary,
    # and a varied diet spreads each macro across many foods.
    # General information only, not medical advice.
    weekly_protein_g=protein_g*7; weekly_carbs_g=carb_g*7
    weekly_fat_g=fat_g*7; weekly_calories=actual_calories*7
    chicken_kg=weekly_protein_g/31*100/1000
    dry_rice_kg=weekly_carbs_g/80*100/1000
    olive_oil_tbsp=weekly_fat_g/14
    weekly_grocery={
        'days':7,'calories':weekly_calories,
        'protein_g':weekly_protein_g,'carbs_g':weekly_carbs_g,
        'fat_g':weekly_fat_g,'fiber_g':fiber_g*7,
        'equivalents':{
            'cooked_chicken_breast_kg':round(chicken_kg,2),
            'cooked_chicken_breast_lb':round(chicken_kg*2.20462,1),
            'dry_rice_kg':round(dry_rice_kg,2),
            'dry_rice_lb':round(dry_rice_kg*2.20462,1),
            'olive_oil_tablespoons':round(olive_oil_tbsp,1),
            'olive_oil_cups':round(olive_oil_tbsp/16,1)},
        'assumptions':{
            'cooked_chicken_breast_protein_g_per_100g':31,
            'dry_rice_carbs_g_per_100g':80,
            'olive_oil_fat_g_per_tablespoon':14},
        'reconciles':(weekly_calories==weekly_protein_g*4
                      +weekly_carbs_g*4+weekly_fat_g*9),
        'note':('General information only, not medical advice. Weekly '
                'totals are exactly 7 times the reported daily '
                'calories and grams. The food equivalents are rough '
                'estimates for scale only, as if one food supplied a '
                'whole macro: cooked chicken breast at about 31 g '
                'protein per 100 g, dry rice at about 80 g carbs per '
                '100 g, and olive oil at about 14 g fat per '
                'tablespoon. That is not a shopping list and not a '
                'suggestion to eat one food per macro. Real foods '
                'and labels vary, so spread each macro across varied '
                'foods and check labels.')}
    # Isocaloric macro swaps. People often want more protein or more
    # carbs without changing calories, and the gram trade is not one
    # to one once fat is involved, because fat carries about 9 kcal
    # a gram against about 4 for protein and carbs. This prices
    # every pairwise trade at a size that keeps whole grams exact:
    # 100 kcal between protein and carbs is 25 g each way, and
    # 180 kcal involving fat is 45 g of protein or carbs against
    # 20 g of fat. Each option shows the resulting daily grams,
    # protein per kg and calorie split, and the calories reconcile
    # exactly by construction. An option is marked not feasible
    # when the current plan does not hold enough of the macro being
    # traded away. These are arithmetic options, not a ranking and
    # not a recommendation: food quality, fiber, appetite and how
    # training feels are not in this math. General information
    # only, not medical advice.
    swap_specs=[
        ('carbs_to_protein','Trade 100 kcal of carbs for protein',
         100,{'protein_g':25,'carbs_g':-25,'fat_g':0}),
        ('protein_to_carbs','Trade 100 kcal of protein for carbs',
         100,{'protein_g':-25,'carbs_g':25,'fat_g':0}),
        ('carbs_to_fat','Trade 180 kcal of carbs for fat',
         180,{'protein_g':0,'carbs_g':-45,'fat_g':20}),
        ('fat_to_carbs','Trade 180 kcal of fat for carbs',
         180,{'protein_g':0,'carbs_g':45,'fat_g':-20}),
        ('protein_to_fat','Trade 180 kcal of protein for fat',
         180,{'protein_g':-45,'carbs_g':0,'fat_g':20}),
        ('fat_to_protein','Trade 180 kcal of fat for protein',
         180,{'protein_g':45,'carbs_g':0,'fat_g':-20})]
    swap_options=[]
    for key,label,kcal_moved,delta in swap_specs:
        new_protein=protein_g+delta['protein_g']
        new_carbs=carb_g+delta['carbs_g']
        new_fat=fat_g+delta['fat_g']
        new_calories=new_protein*4+new_carbs*4+new_fat*9
        swap_options.append({
            'swap':key,'label':label,'kcal_moved':kcal_moved,
            'delta_protein_g':delta['protein_g'],
            'delta_carbs_g':delta['carbs_g'],
            'delta_fat_g':delta['fat_g'],
            'protein_g':new_protein,'carbs_g':new_carbs,
            'fat_g':new_fat,'calories':new_calories,
            'protein_g_per_kg':round(new_protein/kg,2),
            'protein_percent':round(100*new_protein*4/new_calories,1)
                if new_calories else 0.0,
            'carbs_percent':round(100*new_carbs*4/new_calories,1)
                if new_calories else 0.0,
            'fat_percent':round(100*new_fat*9/new_calories,1)
                if new_calories else 0.0,
            'feasible':new_protein>=0 and new_carbs>=0 and new_fat>=0,
            'reconciles':new_calories==actual_calories})
    macro_swaps={
        'calories_held_at':actual_calories,
        'options':swap_options,
        'feasible_options':sum(1 for o in swap_options if o['feasible']),
        'all_reconcile':all(o['reconciles'] for o in swap_options),
        'note':('General information only, not medical advice. Each '
                'trade holds daily calories exactly where they are, '
                'using the general 4, 4 and 9 kcal per gram factors '
                'for protein, carbs and fat, which is why trades '
                'involving fat move fewer grams of fat than grams '
                'of protein or carbs. These are arithmetic options, '
                'not a ranking and not a recommendation. Food '
                'quality, fiber, appetite and how training feels '
                'are not in this math, and the daily totals and '
                'overall diet matter more than any single trade.')}
    # Maintenance uncertainty band. The activity sensitivity check
    # prices picking the wrong activity level, but the maintenance
    # estimate itself is also an estimate: Mifflin St Jeor predicts
    # resting metabolism for a typical person of the same size, and
    # any one person can sit well above or below it. This shows an
    # illustrative plus or minus 10 percent band on maintenance and
    # what it does to the plan: the calorie range that would keep
    # the same surplus or deficit at each end, the carbs that range
    # implies with protein and fat held fixed, and the rate the
    # current calories would actually imply if maintenance really
    # sat at either end. The band is an illustration of the size of
    # the guess, not a confidence interval and not a promise the
    # truth sits inside it. Weigh in trends are how the guess gets
    # corrected. General information only, not medical advice.
    uncertainty_percent=10
    maintenance_low=maintenance*(1-uncertainty_percent/100)
    maintenance_high=maintenance*(1+uncertainty_percent/100)
    def calories_for(maintenance_estimate):
        return int(round((maintenance_estimate+surplus)/10)*10)
    def carbs_for(calorie_target):
        return int(round(max(0,calorie_target-protein_g*4-fat_g*9)/4))
    calories_low=calories_for(maintenance_low)
    calories_high=calories_for(maintenance_high)
    implied_surplus_low=actual_calories-maintenance_low
    implied_surplus_high=actual_calories-maintenance_high
    maintenance_uncertainty={
        'assumed_percent':uncertainty_percent,
        'maintenance_calories':round(maintenance),
        'maintenance_low_calories':round(maintenance_low),
        'maintenance_high_calories':round(maintenance_high),
        'calories_at_low_maintenance':calories_low,
        'calories_at_high_maintenance':calories_high,
        'carbs_at_low_maintenance_g':carbs_for(calories_low),
        'carbs_at_high_maintenance_g':carbs_for(calories_high),
        'planned_rate_lb_week':round(planned_rate,2),
        'implied_surplus_at_low_maintenance':round(implied_surplus_low),
        'implied_surplus_at_high_maintenance':round(implied_surplus_high),
        'implied_rate_at_low_maintenance_lb_week':round(
            implied_surplus_low*7/3500,2),
        'implied_rate_at_high_maintenance_lb_week':round(
            implied_surplus_high*7/3500,2),
        'note':('General information only, not medical advice. '
                'Maintenance is estimated, not measured, so this '
                'shows an illustrative plus or minus 10 percent band '
                'on it. At the low end the current calories are a '
                'bigger surplus than planned, and at the high end '
                'they can be a deficit, which is why the implied '
                'rate range is so wide. The band is not a confidence '
                'interval and the truth can sit outside it. Protein '
                'and fat are held fixed and carbs absorb the '
                'difference. Weigh in trends over a few weeks are '
                'how this guess gets corrected.')}
    # Goal weight macro preview. The dynamic projection shows the
    # calories that keep the planned rate at each milestone, but not
    # what eating looks like once the goal weight is reached and the
    # surplus or deficit stops. This previews maintenance at the
    # target weight with the same rules as today's plan: Mifflin St
    # Jeor at the target weight with the same activity multiplier,
    # protein and fat from the same formulas, carbs filling the
    # rest, plus fiber and water at the new weight. It answers the
    # question people forget to ask, which is whether the goal
    # weight is maintained on more or fewer calories than the plan
    # that gets there. Same height, age and activity are assumed,
    # which will not all hold, and body composition at the goal
    # weight is unknown, so this is a preview to recheck on arrival,
    # not a promise. General information only, not medical advice.
    target_kg=target_lb*0.453592
    goal_maintenance=maintenance_at(target_lb)
    goal_calorie_target=int(round(goal_maintenance/10)*10)
    goal_protein_g=int(round(max(target_lb*0.85,
                                 min(target_lb,target_lb+20)*0.9)))
    goal_fat_g=int(round(max(target_lb*0.35,goal_calorie_target*0.25/9)))
    goal_carb_g=int(round(max(0,goal_calorie_target-goal_protein_g*4
                              -goal_fat_g*9)/4))
    goal_calories=goal_protein_g*4+goal_fat_g*9+goal_carb_g*4
    goal_fiber_g=int(round(goal_calories*14/1000))
    goal_water_ml=int(round(target_kg*35/50)*50)
    goal_weight_preview={
        'target_lb':round(target_lb,1),
        'target_kg':round(target_kg,1),
        'maintenance_calories':round(goal_maintenance),
        'calories':goal_calories,
        'protein_g':goal_protein_g,'carbs_g':goal_carb_g,
        'fat_g':goal_fat_g,'fiber_g':goal_fiber_g,
        'water_ml':goal_water_ml,
        'protein_g_per_kg':round(goal_protein_g/target_kg,2),
        'calories_delta_vs_current_plan':goal_calories-actual_calories,
        'maintenance_delta_vs_current':round(goal_maintenance-maintenance),
        'protein_delta_g':goal_protein_g-protein_g,
        'carbs_delta_g':goal_carb_g-carb_g,
        'fat_delta_g':goal_fat_g-fat_g,
        'fiber_delta_g':goal_fiber_g-fiber_g,
        'water_delta_ml':goal_water_ml-water_ml,
        'reconciles':goal_calories==(goal_protein_g*4+goal_carb_g*4
                                     +goal_fat_g*9),
        'note':('General information only, not medical advice. This '
                'previews maintaining the target weight with the '
                'same height, age, activity and macro formulas as '
                'today, with no surplus or deficit. Those inputs '
                'and body composition will have changed by then, so '
                'treat it as a preview to recheck on arrival, '
                'judged by weigh in trends, not as the exact amount '
                'the goal weight will need.')}
    return {'id':uuid.uuid4().hex[:10],'created':int(time.time()),
      'inputs':{'sex':sex,'age':age,'weight_lb':weight_lb,'target_lb':target_lb,'height_in':height_in,
                'activity':data.get('activity','athlete'),'gain_rate_lb_week':gain_rate,'meals':meals,
                'training_days_per_week':training_days},
      'bmr':round(bmr),'maintenance_calories':round(maintenance),'surplus_calories':round(surplus),
      'calories':actual_calories,'protein_g':protein_g,'fat_g':fat_g,'carbs_g':carb_g,
      'protein_per_lb':round(protein_g/weight_lb,2),'weeks_to_target':round(weeks,1),
      'months_to_target':round(weeks/4.345,1),'gain_lb':round(gain,1),
      'per_meal':{'calories':round(actual_calories/meals),'protein_g':round(protein_g/meals),
                  'fat_g':round(fat_g/meals),'carbs_g':round(carb_g/meals)},
      # Protein spread across the day. Muscle building responds to
      # protein at each meal, and one giant dinner does not fully make
      # up for a protein free breakfast. Roughly 0.4 g per kg of body
      # weight per meal is a common research based target, so this
      # checks the planned per meal amount against it honestly.
      'protein_distribution':{
        'target_per_meal_g':round(0.4*kg),
        'planned_per_meal_g':round(protein_g/meals),
        'meals_planned':meals,
        'meals_to_hit_target':max(1,round(protein_g/max(1,round(0.4*kg)))),
        'note':('Per meal protein is at or above the roughly 0.4 g per kg '
                'target, so the spread looks good.'
                if protein_g/meals>=0.4*kg else
                'Per meal protein is under the roughly 0.4 g per kg target. '
                'Fewer, bigger protein meals or a protein snack would '
                'spread the same daily total better.')},
      'fiber_water':fiber_water,'macros_per_kg':macros_per_kg,
      'calorie_split':calorie_split,'meal_split':meal_split,
      'meal_protein_check':meal_protein_check,
      'leucine_estimate':leucine_estimate,
      'dynamic_projection':dynamic_projection,'rate_assessment':rate_assessment,
      'activity_sensitivity':activity_sensitivity,'weekly_grocery':weekly_grocery,
      'macro_swaps':macro_swaps,
      'maintenance_uncertainty':maintenance_uncertainty,
      'goal_weight_preview':goal_weight_preview,
      'trend':trend,'training_days_per_week':training_days,
      'training_day':day_targets(training_calories),'rest_day':day_targets(rest_calories),
      'weekly_average_calories':weekly_average,
      'adjustment':'Weigh yourself 3 to 4 mornings per week and compare weekly averages. '
                   'If the trend is slower than planned for 2 weeks, move 150 calories '
                   'toward your goal. If it is much faster than planned, move 150 back.',
      'note':('A slower cut usually keeps more muscle than a fast one.' if losing else 'Most of a 15 lb gain will not be pure muscle. A slower gain usually means less fat to lose later.')}
@app.get('/')
def index(): return HTML
@app.post('/api/plan')
def api():
    try: result=plan(request.get_json(force=True))
    except Exception as exc: return jsonify(error=str(exc)),400
    (DATA/f"{result['id']}.json").write_text(json.dumps(result)); return jsonify(result)
@app.post('/api/export')
def export():
    r=request.get_json(force=True); out=io.StringIO(); w=csv.writer(out)
    w.writerow(['metric','value'])
    for key in ('maintenance_calories','surplus_calories','calories','protein_g','carbs_g','fat_g','weeks_to_target'):
        w.writerow([key,r[key]])
    if r.get('fiber_water'):
        w.writerow(['fiber_g',r['fiber_water']['fiber_g']])
        w.writerow(['water_ml',r['fiber_water']['water_ml']])
        w.writerow(['training_day_water_ml',r['fiber_water']['training_day_water_ml']])
    if r.get('macros_per_kg'):
        w.writerow(['body_weight_kg',r['macros_per_kg']['body_weight_kg']])
        w.writerow(['protein_g_per_kg',r['macros_per_kg']['protein_g_per_kg']])
        w.writerow(['carbs_g_per_kg',r['macros_per_kg']['carbs_g_per_kg']])
        w.writerow(['fat_g_per_kg',r['macros_per_kg']['fat_g_per_kg']])
        w.writerow(['protein_position_vs_1.6_to_2.2_g_per_kg',r['macros_per_kg']['protein_position']])
    if r.get('calorie_split'):
        cs=r['calorie_split']
        w.writerow(['protein_kcal',cs['protein_kcal']])
        w.writerow(['carbs_kcal',cs['carbs_kcal']])
        w.writerow(['fat_kcal',cs['fat_kcal']])
        w.writerow(['protein_percent_of_calories',cs['protein_percent']])
        w.writerow(['carbs_percent_of_calories',cs['carbs_percent']])
        w.writerow(['fat_percent_of_calories',cs['fat_percent']])
        w.writerow(['calorie_split_reconciles',cs['reconciles']])
    if r.get('meal_split'):
        for m in r['meal_split']['meals']:
            w.writerow([f"meal_{m['meal']}_calories",m['calories']])
            w.writerow([f"meal_{m['meal']}_protein_g",m['protein_g']])
            w.writerow([f"meal_{m['meal']}_carbs_g",m['carbs_g']])
            w.writerow([f"meal_{m['meal']}_fat_g",m['fat_g']])
        w.writerow(['meal_split_reconciles',r['meal_split']['reconciles']])
    if r.get('meal_protein_check'):
        mpc=r['meal_protein_check']
        w.writerow(['meal_protein_target_per_meal_g',mpc['target_per_meal_g']])
        w.writerow(['meals_meeting_protein_target',mpc['meals_meeting_target']])
        w.writerow(['meals_planned_for_protein_check',mpc['meals_planned']])
        w.writerow(['smallest_meal_protein_g',mpc['smallest_meal_protein_g']])
        w.writerow(['extra_protein_needed_for_all_meals_g',
                    mpc['extra_protein_needed_g']])
        if r.get('meal_split'):
            for m in r['meal_split']['meals']:
                w.writerow([f"meal_{m['meal']}_protein_gap_g",
                            m['protein_gap_g']])
                w.writerow([f"meal_{m['meal']}_meets_protein_target",
                            m['meets_protein_target']])
    if r.get('leucine_estimate'):
        le=r['leucine_estimate']
        w.writerow(['leucine_assumed_percent_of_protein',
                    le['assumed_leucine_percent_of_protein']])
        w.writerow(['leucine_reference_per_meal_g_rough_estimate',
                    le['reference_per_meal_g']])
        w.writerow(['leucine_daily_estimate_g_rough_estimate',
                    le['daily_leucine_estimate_g']])
        w.writerow(['leucine_average_per_meal_g_rough_estimate',
                    le['average_per_meal_g']])
        w.writerow(['leucine_smallest_meal_g_rough_estimate',
                    le['smallest_meal_g']])
        w.writerow(['leucine_largest_meal_g_rough_estimate',
                    le['largest_meal_g']])
        w.writerow(['meals_at_or_above_leucine_reference_rough_estimate',
                    le['meals_at_or_above_reference']])
        if r.get('meal_split'):
            for m in r['meal_split']['meals']:
                if 'leucine_estimate_g' in m:
                    w.writerow([f"meal_{m['meal']}_leucine_estimate_g_rough_estimate",
                                m['leucine_estimate_g']])
    if r.get('dynamic_projection'):
        dp=r['dynamic_projection']
        w.writerow(['linear_weeks_to_target',dp['linear_weeks_to_target']])
        w.writerow(['fixed_calorie_weeks_to_target',dp['fixed_calorie_weeks_to_target']])
        w.writerow(['weight_after_12_weeks_fixed_calories',dp['weight_after_12_weeks_fixed_calories']])
        w.writerow(['equilibrium_weight_lb',dp['equilibrium_weight_lb']])
        for m in dp['milestones']:
            w.writerow([f"milestone_{m['weight_lb']}_lb_maintenance_calories",m['maintenance_calories']])
            w.writerow([f"milestone_{m['weight_lb']}_lb_calories_to_keep_rate",m['calories_to_keep_rate']])
    if r.get('rate_assessment'):
        ra=r['rate_assessment']
        w.writerow(['planned_rate_lb_week',ra['planned_rate_lb_week']])
        w.writerow(['planned_rate_lb_month',ra['planned_rate_lb_month']])
        w.writerow(['rate_percent_body_weight_per_week',ra['percent_body_weight_per_week']])
        w.writerow(['rate_percent_at_target_weight',ra['percent_at_target_weight']])
        w.writerow(['rate_sensible_range_lb_week',
                    ' to '.join(str(v) for v in ra['sensible_range_lb_week'])
                    if ra['sensible_range_lb_week'] else ''])
        w.writerow(['rate_position',ra['position']])
        w.writerow(['rate_verdict',ra['verdict']])
    if r.get('activity_sensitivity'):
        sens=r['activity_sensitivity']
        w.writerow(['activity_chosen',sens['chosen_activity']])
        w.writerow(['activity_one_step_swing_calories',
                    sens['one_step_swing_calories']])
        for level in sens['levels']:
            w.writerow([f"activity_{level['activity']}_maintenance_calories",
                        level['maintenance_calories']])
            w.writerow([f"activity_{level['activity']}_calories",
                        level['calories']])
            w.writerow([f"activity_{level['activity']}_carbs_g",
                        level['carbs_g']])
            w.writerow([f"activity_{level['activity']}_delta_vs_current_plan",
                        level['delta_vs_current_plan']])
    if r.get('weekly_grocery'):
        wg=r['weekly_grocery']; eq=wg['equivalents']
        w.writerow(['weekly_calories',wg['calories']])
        w.writerow(['weekly_protein_g',wg['protein_g']])
        w.writerow(['weekly_carbs_g',wg['carbs_g']])
        w.writerow(['weekly_fat_g',wg['fat_g']])
        w.writerow(['weekly_fiber_g',wg['fiber_g']])
        w.writerow(['weekly_protein_as_cooked_chicken_breast_kg_rough_estimate',
                    eq['cooked_chicken_breast_kg']])
        w.writerow(['weekly_protein_as_cooked_chicken_breast_lb_rough_estimate',
                    eq['cooked_chicken_breast_lb']])
        w.writerow(['weekly_carbs_as_dry_rice_kg_rough_estimate',
                    eq['dry_rice_kg']])
        w.writerow(['weekly_carbs_as_dry_rice_lb_rough_estimate',
                    eq['dry_rice_lb']])
        w.writerow(['weekly_fat_as_olive_oil_tablespoons_rough_estimate',
                    eq['olive_oil_tablespoons']])
        w.writerow(['weekly_fat_as_olive_oil_cups_rough_estimate',
                    eq['olive_oil_cups']])
        w.writerow(['weekly_grocery_reconciles',wg['reconciles']])
    if r.get('macro_swaps'):
        ms=r['macro_swaps']
        w.writerow(['macro_swap_calories_held_at',ms['calories_held_at']])
        w.writerow(['macro_swap_feasible_options',ms['feasible_options']])
        w.writerow(['macro_swap_all_reconcile',ms['all_reconcile']])
        for o in ms['options']:
            w.writerow([f"macro_swap_{o['swap']}_kcal_moved",o['kcal_moved']])
            w.writerow([f"macro_swap_{o['swap']}_protein_g",o['protein_g']])
            w.writerow([f"macro_swap_{o['swap']}_carbs_g",o['carbs_g']])
            w.writerow([f"macro_swap_{o['swap']}_fat_g",o['fat_g']])
            w.writerow([f"macro_swap_{o['swap']}_calories",o['calories']])
            w.writerow([f"macro_swap_{o['swap']}_protein_g_per_kg",
                        o['protein_g_per_kg']])
            w.writerow([f"macro_swap_{o['swap']}_feasible",o['feasible']])
    if r.get('maintenance_uncertainty'):
        mu=r['maintenance_uncertainty']
        w.writerow(['maintenance_uncertainty_assumed_percent',
                    mu['assumed_percent']])
        w.writerow(['maintenance_low_calories_estimate',
                    mu['maintenance_low_calories']])
        w.writerow(['maintenance_high_calories_estimate',
                    mu['maintenance_high_calories']])
        w.writerow(['calories_at_low_maintenance_estimate',
                    mu['calories_at_low_maintenance']])
        w.writerow(['calories_at_high_maintenance_estimate',
                    mu['calories_at_high_maintenance']])
        w.writerow(['carbs_at_low_maintenance_g_estimate',
                    mu['carbs_at_low_maintenance_g']])
        w.writerow(['carbs_at_high_maintenance_g_estimate',
                    mu['carbs_at_high_maintenance_g']])
        w.writerow(['implied_rate_at_low_maintenance_lb_week_estimate',
                    mu['implied_rate_at_low_maintenance_lb_week']])
        w.writerow(['implied_rate_at_high_maintenance_lb_week_estimate',
                    mu['implied_rate_at_high_maintenance_lb_week']])
    if r.get('goal_weight_preview'):
        gp=r['goal_weight_preview']
        w.writerow(['goal_weight_target_lb',gp['target_lb']])
        w.writerow(['goal_weight_maintenance_calories_estimate',
                    gp['maintenance_calories']])
        w.writerow(['goal_weight_calories_estimate',gp['calories']])
        w.writerow(['goal_weight_protein_g_estimate',gp['protein_g']])
        w.writerow(['goal_weight_carbs_g_estimate',gp['carbs_g']])
        w.writerow(['goal_weight_fat_g_estimate',gp['fat_g']])
        w.writerow(['goal_weight_fiber_g_estimate',gp['fiber_g']])
        w.writerow(['goal_weight_water_ml_estimate',gp['water_ml']])
        w.writerow(['goal_weight_protein_g_per_kg_estimate',
                    gp['protein_g_per_kg']])
        w.writerow(['goal_weight_calories_delta_vs_current_plan',
                    gp['calories_delta_vs_current_plan']])
        w.writerow(['goal_weight_preview_reconciles',gp['reconciles']])
    if r.get('training_day') and r.get('rest_day'):
        w.writerow(['training_days_per_week',r.get('training_days_per_week','')])
        w.writerow(['training_day_calories',r['training_day']['calories']])
        w.writerow(['training_day_carbs_g',r['training_day']['carbs_g']])
        w.writerow(['rest_day_calories',r['rest_day']['calories']])
        w.writerow(['rest_day_carbs_g',r['rest_day']['carbs_g']])
        w.writerow(['weekly_average_calories',r.get('weekly_average_calories','')])
    return send_file(io.BytesIO(out.getvalue().encode()),mimetype='text/csv',as_attachment=True,download_name='muscle-macro-plan.csv')
HTML=r'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Muscle Macro Planner</title>
<style>body{font-family:Arial;background:#121410;color:#f2f5ee;margin:0}main{max-width:1050px;margin:auto;padding:20px}.card{background:#1b2118;border:1px solid #39462f;border-radius:14px;padding:16px;margin:14px 0}
input,select,textarea{padding:10px;border-radius:8px;border:1px solid #5b6b4d;background:#121410;color:white;margin:4px}button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer;margin:4px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}.big{font-size:36px;font-weight:800}.muted{color:#c3cdb8}label{display:inline-block;margin:6px}</style>
<main><h1>Muscle Macro Planner</h1><p class="muted">Estimate calories, protein, carbs and fat for gaining muscle without gaining too much fat.</p>
<section class="card"><h2>Your numbers</h2>
<label>Sex <select id="sex"><option value="male">Male</option><option value="female">Female</option></select></label>
<label>Age <input id="age" type="number" value="16"></label>
<label>Current weight lb <input id="weight" type="number" value="160"></label>
<label>Target weight lb <input id="target" type="number" value="175"></label>
<label>Height inches <input id="height" type="number" value="70"></label>
<label>Activity <select id="activity"><option value="sedentary">Mostly sitting</option><option value="light">Light training</option>
<option value="moderate">Training 3 to 5 days</option><option value="athlete" selected>Athlete, soccer and swim</option>
<option value="very_active">Very active, two sessions some days</option></select></label>
<label>Gain rate <select id="rate"><option value="0.25">Slow and lean, 0.25 lb/week</option>
<option value="0.35" selected>Balanced, 0.35 lb/week</option><option value="0.5">Faster, 0.5 lb/week</option></select></label>
<label>Meals per day <input id="meals" type="number" min="2" max="6" value="4"></label>
<label>Training days per week <input id="trainingDays" type="number" min="0" max="7" value="5"></label>
<label>Recent weigh ins, one per line as YYYY-MM-DD weight lb (optional, 3 or more over 14 days)
<textarea id="weighIns" rows="4" cols="32" placeholder="2026-12-01 160.0"></textarea></label>
<button onclick="calculate()">Build my plan</button></section>
<section class="card" id="results" style="display:none"><h2>Daily targets</h2><div class="cards" id="cards"></div><div id="details"></div>
<button onclick="exportCsv()">Export CSV</button></section></main>
<script>let result=null;const $=id=>document.getElementById(id);
async function calculate(){const body={sex:$('sex').value,age:+$('age').value,weight_lb:+$('weight').value,target_lb:+$('target').value,
 height_in:+$('height').value,activity:$('activity').value,gain_rate_lb_week:+$('rate').value,meals:+$('meals').value,training_days_per_week:+$('trainingDays').value,
 weigh_ins:$('weighIns').value.split('\n').map(l=>l.trim()).filter(Boolean).map(l=>{const p=l.split(/\s+/);return{date:p[0],weight_lb:+p[1]};})};
 const r=await fetch('/api/plan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});result=await r.json();
 if(result.error)return alert(result.error);$('results').style.display='block';
 $('cards').innerHTML=[['Calories',result.calories],['Protein',result.protein_g+' g'],['Carbs',result.carbs_g+' g'],['Fat',result.fat_g+' g']]
 .map(([k,v])=>`<div class="card"><div class="big">${v}</div>${k} per day</div>`).join('');
 $('details').innerHTML=`<p>Estimated maintenance: <b>${result.maintenance_calories} calories</b>. Adjustment from maintenance: <b>${result.surplus_calories>=0?'+':''}${result.surplus_calories} calories</b>.</p>
 <p>Protein is ${result.protein_per_lb} g per lb of current body weight.</p>
 <p>Calorie split: protein <b>${result.calorie_split.protein_percent}%</b> (${result.calorie_split.protein_kcal} kcal), carbs <b>${result.calorie_split.carbs_percent}%</b> (${result.calorie_split.carbs_kcal} kcal), fat <b>${result.calorie_split.fat_percent}%</b> (${result.calorie_split.fat_kcal} kcal). Sanity check: macro calories add to ${result.calorie_split.macro_kcal_total} of ${result.calorie_split.reported_calories} reported calories, percents add to ${result.calorie_split.percent_sum}%, so the split ${result.calorie_split.reconciles?'reconciles':'does not reconcile, check the numbers'}.</p><p class="muted">${result.calorie_split.note}</p>
 <p>Per kg of body weight (${result.macros_per_kg.body_weight_kg} kg): protein <b>${result.macros_per_kg.protein_g_per_kg} g/kg</b>, carbs <b>${result.macros_per_kg.carbs_g_per_kg} g/kg</b>, fat <b>${result.macros_per_kg.fat_g_per_kg} g/kg</b>. Protein sits <b>${result.macros_per_kg.protein_position}</b> the general 1.6 to 2.2 g/kg guidance range.</p><p class="muted">${result.macros_per_kg.note}</p>
 <p>At this rate, changing by ${result.gain_lb} lb takes about <b>${result.weeks_to_target} weeks</b> (${result.months_to_target} months).</p>
 ${result.rate_assessment&&result.rate_assessment.sensible_range_lb_week?`<p>Rate check: <b>${result.rate_assessment.verdict}</b>. The planned ${result.rate_assessment.planned_rate_lb_week} lb a week is about <b>${result.rate_assessment.percent_body_weight_per_week}% of body weight a week</b> (${result.rate_assessment.planned_rate_lb_month} lb a month, ${result.rate_assessment.percent_at_target_weight}% a week by target weight), against a general sensible range of ${result.rate_assessment.sensible_range_lb_week[0]} to ${result.rate_assessment.sensible_range_lb_week[1]} lb a week at your current weight.</p><p class="muted">${result.rate_assessment.note}</p>`:''}
 ${result.activity_sensitivity?`<p>Activity level sensitivity: at the chosen <b>${result.activity_sensitivity.chosen_activity}</b> level the plan is <b>${result.calories} calories</b>. One level ${result.activity_sensitivity.one_step_down?`down (${result.activity_sensitivity.one_step_down.activity}) it would be <b>${result.activity_sensitivity.one_step_down.calories} calories</b> (${result.activity_sensitivity.one_step_down.delta_vs_current_plan} from today, ${result.activity_sensitivity.one_step_down.carbs_g} g carbs)`:''}${result.activity_sensitivity.one_step_down&&result.activity_sensitivity.one_step_up?', and one level ':''}${result.activity_sensitivity.one_step_up?`up (${result.activity_sensitivity.one_step_up.activity}) it would be <b>${result.activity_sensitivity.one_step_up.calories} calories</b> (+${result.activity_sensitivity.one_step_up.delta_vs_current_plan} from today, ${result.activity_sensitivity.one_step_up.carbs_g} g carbs)`:''}. That one step swing of about <b>${result.activity_sensitivity.one_step_swing_calories} calories</b> is the rough uncertainty in the activity guess.</p><p class="muted">${result.activity_sensitivity.note}</p>`:''}
 <p>Split across meals: about <b>${result.per_meal.calories} calories</b> and <b>${result.per_meal.protein_g} g protein</b> per meal.</p>
 <p>Meal by meal split (${result.meal_split.meals_planned} meals, protein even, carbs and fat follow meal size): ${result.meal_split.meals.map(m=>`Meal ${m.meal} <b>${m.calories} cal</b>, ${m.protein_g} g protein (${m.protein_gap_g>=0?'+':''}${m.protein_gap_g} g against the per meal target, about ${m.leucine_estimate_g} g leucine estimated), ${m.carbs_g} g carbs, ${m.fat_g} g fat (${m.calorie_share_percent}% of the day)`).join('; ')}. Meal grams add up to the daily totals exactly.</p><p class="muted">${result.meal_split.note}</p>
 ${result.meal_protein_check?`<p>Per meal protein check: <b>${result.meal_protein_check.meals_meeting_target} of ${result.meal_protein_check.meals_planned} meals</b> meet the rough general target of about <b>${result.meal_protein_check.target_per_meal_g} g protein a meal</b> (0.4 g per kg), smallest meal <b>${result.meal_protein_check.smallest_meal_protein_g} g</b>${result.meal_protein_check.extra_protein_needed_g?`, and every meal hitting the target would take about <b>${result.meal_protein_check.extra_protein_needed_g} g more protein</b> than the ${result.meal_protein_check.daily_protein_g} g daily total`:''}.</p><p class="muted">${result.meal_protein_check.note}</p>`:''}
 ${result.leucine_estimate?`<p>Leucine estimate per meal: about <b>${result.leucine_estimate.average_per_meal_g} g a meal</b> on average (smallest meal <b>${result.leucine_estimate.smallest_meal_g} g</b>, largest <b>${result.leucine_estimate.largest_meal_g} g</b>, about <b>${result.leucine_estimate.daily_leucine_estimate_g} g a day</b>), assuming leucine is about ${result.leucine_estimate.assumed_leucine_percent_of_protein}% of protein. That puts <b>${result.leucine_estimate.meals_at_or_above_reference} of ${result.leucine_estimate.meals_planned} meals</b> at or above the rough general reference point of about ${result.leucine_estimate.reference_per_meal_g} g a meal, which would take about ${result.leucine_estimate.protein_needed_for_reference_g} g of protein a meal at that assumption. Across a ${result.leucine_estimate.assumed_range_percent_of_protein[0]} to ${result.leucine_estimate.assumed_range_percent_of_protein[1]}% source range the smallest meal could be about ${result.leucine_estimate.smallest_meal_range_g[0]} to ${result.leucine_estimate.smallest_meal_range_g[1]} g.</p><p class="muted">${result.leucine_estimate.note}</p>`:''}
 <p>Training days (${result.training_days_per_week} a week): <b>${result.training_day.calories} calories</b>, ${result.training_day.carbs_g} g carbs. Rest days: <b>${result.rest_day.calories} calories</b>, ${result.rest_day.carbs_g} g carbs. Protein and fat stay the same, and the weekly average stays about ${result.weekly_average_calories} calories.</p>
 <p>Fiber target: about <b>${result.fiber_water.fiber_g} g a day</b> (${result.fiber_water.fiber_per_meal_g} g per meal). Water starting point: about <b>${result.fiber_water.water_liters} liters</b> (${result.fiber_water.water_cups} cups), range ${result.fiber_water.water_range_ml[0]} to ${result.fiber_water.water_range_ml[1]} ml, plus about 500 ml on training days.</p><p class="muted">${result.fiber_water.note}</p>
 ${result.weekly_grocery?`<p>Weekly grocery scale: one week of this plan is <b>${result.weekly_grocery.calories} calories</b>, <b>${result.weekly_grocery.protein_g} g protein</b>, <b>${result.weekly_grocery.carbs_g} g carbs</b>, <b>${result.weekly_grocery.fat_g} g fat</b> and about <b>${result.weekly_grocery.fiber_g} g fiber</b>. For rough scale only, that protein is about <b>${result.weekly_grocery.equivalents.cooked_chicken_breast_kg} kg (${result.weekly_grocery.equivalents.cooked_chicken_breast_lb} lb) of cooked chicken breast</b>, the carbs are about <b>${result.weekly_grocery.equivalents.dry_rice_kg} kg (${result.weekly_grocery.equivalents.dry_rice_lb} lb) of dry rice</b>, and the fat is about <b>${result.weekly_grocery.equivalents.olive_oil_tablespoons} tablespoons (${result.weekly_grocery.equivalents.olive_oil_cups} cups) of olive oil</b>, as if one food supplied each whole macro.</p><p class="muted">${result.weekly_grocery.note}</p>`:''}
 ${result.macro_swaps?`<p>Isocaloric macro swaps, holding calories at <b>${result.macro_swaps.calories_held_at}</b>: ${result.macro_swaps.options.map(o=>`${o.label} gives <b>${o.protein_g} g protein</b> (${o.protein_g_per_kg} g/kg, ${o.protein_percent}% of calories), <b>${o.carbs_g} g carbs</b> (${o.carbs_percent}%) and <b>${o.fat_g} g fat</b> (${o.fat_percent}%)${o.feasible?'':' (not feasible, the current plan does not hold enough of the macro traded away)'}`).join('; ')}.</p><p class="muted">${result.macro_swaps.note}</p>`:''}
 ${result.maintenance_uncertainty?`<p>Maintenance uncertainty band: maintenance is estimated at <b>${result.maintenance_uncertainty.maintenance_calories} calories</b>, and an illustrative plus or minus ${result.maintenance_uncertainty.assumed_percent}% band puts it anywhere from <b>${result.maintenance_uncertainty.maintenance_low_calories} to ${result.maintenance_uncertainty.maintenance_high_calories} calories</b>. Keeping the same planned rate across that band would take <b>${result.maintenance_uncertainty.calories_at_low_maintenance} to ${result.maintenance_uncertainty.calories_at_high_maintenance} calories</b> (${result.maintenance_uncertainty.carbs_at_low_maintenance_g} to ${result.maintenance_uncertainty.carbs_at_high_maintenance_g} g carbs with protein and fat fixed). At today's ${result.calories} calories the implied rate would be about <b>${result.maintenance_uncertainty.implied_rate_at_low_maintenance_lb_week} lb a week</b> if maintenance is really at the low end, or about <b>${result.maintenance_uncertainty.implied_rate_at_high_maintenance_lb_week} lb a week</b> at the high end, against ${result.maintenance_uncertainty.planned_rate_lb_week} planned.</p><p class="muted">${result.maintenance_uncertainty.note}</p>`:''}
 ${result.goal_weight_preview?`<p>Goal weight preview: maintaining <b>${result.goal_weight_preview.target_lb} lb</b> is estimated at <b>${result.goal_weight_preview.calories} calories</b> (${result.goal_weight_preview.calories_delta_vs_current_plan>=0?'+':''}${result.goal_weight_preview.calories_delta_vs_current_plan} against today's plan), with <b>${result.goal_weight_preview.protein_g} g protein</b> (${result.goal_weight_preview.protein_g_per_kg} g per kg), <b>${result.goal_weight_preview.carbs_g} g carbs</b>, <b>${result.goal_weight_preview.fat_g} g fat</b>, about ${result.goal_weight_preview.fiber_g} g fiber and ${result.goal_weight_preview.water_ml} ml water, once the surplus or deficit stops.</p><p class="muted">${result.goal_weight_preview.note}</p>`:''}
 ${result.dynamic_projection.equilibrium_weight_lb!==null?`<p>Dynamic projection: the ${result.dynamic_projection.linear_weeks_to_target} week timeline assumes calories adjust as maintenance moves. At today's fixed ${result.calories} calories it would take about <b>${result.dynamic_projection.fixed_calorie_weeks_to_target===null?'longer than the plan allows, progress stalls near '+result.dynamic_projection.equilibrium_weight_lb+' lb':result.dynamic_projection.fixed_calorie_weeks_to_target+' weeks'}</b>, reaching about <b>${result.dynamic_projection.weight_after_12_weeks_fixed_calories} lb</b> after 12 weeks, because the gap to maintenance shrinks as weight changes.${result.dynamic_projection.milestones.length?' Check in milestones: '+result.dynamic_projection.milestones.map(m=>`at ${m.weight_lb} lb maintenance is about ${m.maintenance_calories} calories, so about <b>${m.calories_to_keep_rate} calories</b> keeps the planned rate (${m.change_from_current_plan>=0?'+':''}${m.change_from_current_plan} from today)`).join('; ')+'.':''}</p><p class="muted">${result.dynamic_projection.note}</p>`:''}
 <p>${result.adjustment}</p>${result.trend?`<p><b>Weigh in trend:</b> ${result.trend.actual_rate_lb_week===null?'not enough data yet':result.trend.actual_rate_lb_week+' lb/week against a planned '+result.trend.planned_rate_lb_week+' lb/week'}. ${result.trend.message}${result.trend.suggested_calories&&result.trend.calorie_adjustment?' Suggested target: <b>'+result.trend.suggested_calories+' calories</b>.':''}</p><p class="muted">${result.trend.note}</p>`:''}<p class="muted">${result.note}</p>`;}
async function exportCsv(){const r=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)});
 const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download='muscle-macro-plan.csv';a.click();}
calculate();</script>'''
if __name__=='__main__': app.run(host='127.0.0.1',port=5005)
