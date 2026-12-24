from app import plan
def test_160_to_175_plan_is_sensible():
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,'height_in':70,
                 'activity':'athlete','gain_rate_lb_week':0.35,'meals':4})
    assert 2800 <= result['calories'] <= 3600
    assert 130 <= result['protein_g'] <= 175
    assert result['weeks_to_target'] > 40

def test_meals_and_cut_target():
    import pytest
    base={'sex':'male','age':16,'weight_lb':160,'target_lb':175,'height_in':70,'activity':'athlete','meals':4}
    with pytest.raises(ValueError):
        plan({**base,'meals':0})
    cut=plan({**base,'target_lb':150})
    assert cut['surplus_calories']<0 and cut['weeks_to_target']>0

def _weigh_ins(weights,start_day=1):
    return [{'date':f'2026-12-{start_day+i*7:02d}','weight_lb':w} for i,w in enumerate(weights)]

def test_trend_adjustment_too_slow_adds_calories():
    from app import trend_adjustment
    # Flat for 3 weeks against a planned 0.35 lb per week gain.
    result=trend_adjustment(_weigh_ins([160.0,160.1,159.9,160.0]),0.35,current_calories=3200)
    assert result['status']=='too_slow' and abs(result['actual_rate_lb_week'])<0.1
    assert result['calorie_adjustment']==200  # 0.35*500=175, rounded to nearest 50
    assert result['suggested_calories']==3400

def test_trend_adjustment_on_track_fast_and_insufficient():
    from app import trend_adjustment
    on=trend_adjustment(_weigh_ins([160.0,160.4,160.7,161.1]),0.35,current_calories=3200)
    assert on['status']=='on_track' and on['calorie_adjustment']==0
    fast=trend_adjustment(_weigh_ins([160.0,161.0,162.0,163.0]),0.35,current_calories=3200)
    assert fast['status']=='too_fast' and fast['calorie_adjustment']==-300  # capped
    short=trend_adjustment(_weigh_ins([160.0,161.0]),0.35)
    assert short['status']=='insufficient_data' and short['calorie_adjustment']==0

def test_plan_includes_trend_from_weigh_ins():
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,'height_in':70,
                 'activity':'athlete','gain_rate_lb_week':0.35,'meals':4,
                 'weigh_ins':_weigh_ins([160.0,160.1,159.9,160.0])})
    assert result['trend']['status']=='too_slow'
    assert result['trend']['suggested_calories']==result['calories']+200

def test_training_and_rest_day_targets_keep_weekly_average():
    base={'sex':'male','age':16,'weight_lb':160,'target_lb':175,'height_in':70,
          'activity':'athlete','gain_rate_lb_week':0.35,'meals':4}
    result=plan({**base,'training_days_per_week':5})
    assert result['training_day']['calories']>result['calories']>result['rest_day']['calories']
    # Protein and fat stay put, carbs carry the difference.
    assert result['training_day']['protein_g']==result['rest_day']['protein_g']==result['protein_g']
    assert result['training_day']['fat_g']==result['rest_day']['fat_g']==result['fat_g']
    assert result['training_day']['carbs_g']>result['rest_day']['carbs_g']
    # Weekly average matches the daily target within rounding to tens.
    assert abs(result['weekly_average_calories']-result['calories'])<=5

def test_training_days_edges_and_invalid():
    import pytest
    base={'sex':'male','age':16,'weight_lb':160,'target_lb':175,'height_in':70,
          'activity':'athlete','meals':4}
    every=plan({**base,'training_days_per_week':7})
    assert every['training_day']['calories']==every['rest_day']['calories']==every['calories']
    none=plan({**base,'training_days_per_week':0})
    assert none['training_day']['calories']==none['rest_day']['calories']==none['calories']
    with pytest.raises(ValueError):
        plan({**base,'training_days_per_week':8})
    with pytest.raises(ValueError):
        plan({**base,'training_days_per_week':2.5})

def test_protein_distribution_check():
    base={'sex':'male','age':16,'weight_lb':160,'target_lb':175,'height_in':70,'activity':'athlete'}
    four=plan({**base,'meals':4})['protein_distribution']
    assert four['target_per_meal_g']==round(0.4*160*0.453592)
    assert four['planned_per_meal_g']>=four['target_per_meal_g']-2
    eight=plan({**base,'meals':8})['protein_distribution']
    assert eight['planned_per_meal_g']<eight['target_per_meal_g']
    assert 'under' in eight['note']

def test_fiber_and_water_targets():
    base={'sex':'male','age':16,'weight_lb':160,'target_lb':175,'height_in':70,
          'activity':'athlete','meals':4}
    result=plan(base)
    fw=result['fiber_water']
    # Fiber scales with calories at about 14 grams per 1000 calories.
    assert fw['fiber_g']==round(result['calories']*14/1000)
    assert 35<=fw['fiber_g']<=55
    assert fw['fiber_per_meal_g']==round(fw['fiber_g']/4,1)
    # Water is 35 ml per kg rounded to the nearest 50 ml, inside the
    # stated 30 to 40 ml per kg range, with more on training days.
    kg=160*0.453592
    assert fw['water_ml']==round(kg*35/50)*50
    assert fw['water_range_ml'][0]<=fw['water_ml']<=fw['water_range_ml'][1]
    assert fw['training_day_water_ml']==fw['water_ml']+500
    assert fw['water_liters']==round(fw['water_ml']/1000,2)
    assert 'not medical advice' in fw['note']

def test_fiber_scales_with_calories():
    base={'sex':'male','age':16,'weight_lb':160,'target_lb':175,'height_in':70,'meals':4}
    light=plan({**base,'activity':'sedentary'})['fiber_water']
    heavy=plan({**base,'activity':'very_active'})['fiber_water']
    assert heavy['fiber_g']>light['fiber_g']
    # Same body weight, so the water starting point does not move.
    assert heavy['water_ml']==light['water_ml']

def test_macros_per_kg_and_protein_guidance_range():
    base={'sex':'male','age':16,'weight_lb':160,'target_lb':175,'height_in':70,
          'activity':'athlete','meals':4}
    result=plan(base); mpk=result['macros_per_kg']; kg=160*0.453592
    assert mpk['body_weight_kg']==round(kg,1)
    assert mpk['protein_g_per_kg']==round(result['protein_g']/kg,2)
    assert mpk['carbs_g_per_kg']==round(result['carbs_g']/kg,2)
    assert mpk['fat_g_per_kg']==round(result['fat_g']/kg,2)
    assert mpk['protein_guidance_range_g_per_kg']==[1.6,2.2]
    # Default plan protein lands inside the general range.
    assert 1.6<=mpk['protein_g_per_kg']<=2.2
    assert mpk['protein_position']=='within'
    assert 'not medical advice' in mpk['note']

def test_macros_per_kg_above_range_and_scales_with_weight():
    # A much higher target weight pushes planned protein above the
    # general range, and the report says so plainly.
    result=plan({'sex':'male','age':16,'weight_lb':80,'target_lb':120,
                 'height_in':64,'activity':'athlete','meals':4})
    mpk=result['macros_per_kg']
    assert mpk['protein_g_per_kg']>2.2 and mpk['protein_position']=='above'
    # Same grams at double the body weight would halve g per kg, so a
    # heavier person on a similar plan reads lower per kg.
    heavy=plan({'sex':'male','age':16,'weight_lb':320,'target_lb':320,
                'height_in':72,'activity':'sedentary','meals':4})
    assert heavy['macros_per_kg']['body_weight_kg']==round(320*0.453592,1)
    assert heavy['macros_per_kg']['protein_g_per_kg']==round(
        heavy['protein_g']/(320*0.453592),2)

def test_calorie_split_percent_reconciles():
    # Default plan: 158 g protein, 470 g carbs, 93 g fat. With the
    # general 4, 4 and 9 kcal per gram factors that is 632, 1880 and
    # 837 kcal, adding to the reported 3349 calories.
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,
                 'height_in':70,'activity':'athlete',
                 'gain_rate_lb_week':0.35,'meals':4})
    cs=result['calorie_split']
    assert cs['protein_kcal']==result['protein_g']*4
    assert cs['carbs_kcal']==result['carbs_g']*4
    assert cs['fat_kcal']==result['fat_g']*9
    assert cs['macro_kcal_total']==result['calories']==cs['reported_calories']
    assert (cs['protein_percent'],cs['carbs_percent'],cs['fat_percent'])==(
        18.9,56.1,25.0)
    assert cs['percent_sum']==100.0
    assert cs['reconciles'] is True
    assert cs['rounding_difference_kcal']==(
        cs['reported_calories']-cs['planned_calories_before_rounding'])
    assert 'not medical advice' in cs['note']

def test_calorie_split_reconciles_for_cut_and_maintenance():
    # The sanity check must hold for other plan shapes too, not just the
    # default gain plan, and percents stay inside 0 to 100.
    base={'sex':'female','age':20,'weight_lb':140,'height_in':66,
          'activity':'moderate','meals':3}
    for target in (130,140,155):
        result=plan({**base,'target_lb':target})
        cs=result['calorie_split']
        assert cs['macro_kcal_total']==result['calories']
        assert abs(cs['percent_sum']-100)<=0.2
        assert cs['reconciles'] is True
        for key in ('protein_percent','carbs_percent','fat_percent'):
            assert 0<cs[key]<100

def test_meal_split_template_reconciles_exactly():
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,
                 'height_in':70,'activity':'athlete','gain_rate_lb_week':0.35,
                 'meals':4,'training_days_per_week':5})
    split=result['meal_split']
    assert [m['template_share_percent'] for m in split['meals']]==[25,30,30,15]
    # Protein stays even across meals while carbs and fat follow meal
    # size, so the snack is smallest but still carries real protein.
    proteins=[m['protein_g'] for m in split['meals']]
    assert max(proteins)-min(proteins)<=1
    assert split['meals'][3]['carbs_g']<split['meals'][1]['carbs_g']
    assert split['meals'][3]['calories']<split['meals'][1]['calories']
    # Every macro and the derived meal calories add up exactly.
    assert split['totals']=={'protein_g':result['protein_g'],
                             'carbs_g':result['carbs_g'],
                             'fat_g':result['fat_g'],
                             'calories':result['calories']}
    assert split['reconciles'] is True
    for m in split['meals']:
        assert m['calories']==m['protein_g']*4+m['carbs_g']*4+m['fat_g']*9

def test_meal_split_reconciles_for_every_meal_count():
    for meals in range(1,9):
        result=plan({'sex':'female','age':30,'weight_lb':140,'target_lb':130,
                     'height_in':65,'activity':'moderate','meals':meals})
        split=result['meal_split']
        assert len(split['meals'])==meals
        assert sum(m['template_share_percent'] for m in split['meals'])==100
        assert sum(m['protein_g'] for m in split['meals'])==result['protein_g']
        assert sum(m['carbs_g'] for m in split['meals'])==result['carbs_g']
        assert sum(m['fat_g'] for m in split['meals'])==result['fat_g']
        assert sum(m['calories'] for m in split['meals'])==result['calories']
        assert split['reconciles'] is True
    # One meal is the whole day, unchanged.
    single=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,
                 'height_in':70,'meals':1})['meal_split']['meals'][0]
    assert single['calorie_share_percent']==100.0

def test_dynamic_projection_default_gain():
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,
                 'height_in':70,'activity':'athlete','gain_rate_lb_week':0.35,
                 'meals':4,'training_days_per_week':5})
    dp=result['dynamic_projection']
    # Milestones every 5 lb: maintenance rises with weight, so keeping
    # the planned rate takes more calories at each check in.
    assert [m['weight_lb'] for m in dp['milestones']]==[165.0,170.0,175.0]
    assert [m['maintenance_calories'] for m in dp['milestones']]==[3212,3253,3294]
    assert [m['calories_to_keep_rate'] for m in dp['milestones']]==[3390,3430,3470]
    assert dp['milestones'][-1]['change_from_current_plan']==121
    # Fixed calories slow down as the surplus shrinks, so the honest
    # timeline is much longer than the linear one.
    assert dp['linear_weeks_to_target']==42.9
    assert dp['fixed_calorie_weeks_to_target']==72
    assert dp['fixed_calorie_weeks_to_target']>dp['linear_weeks_to_target']
    assert dp['weight_after_12_weeks_fixed_calories']==163.9
    assert dp['equilibrium_weight_lb']==181.7
    assert 'not medical advice' in dp['note']

def test_dynamic_projection_cut_stall_and_maintenance():
    # A cut mirrors the gain: maintenance falls, fixed calories slow,
    # and keeping the rate means eating less at each milestone.
    cut=plan({'sex':'female','age':30,'weight_lb':160,'target_lb':145,
              'height_in':65,'activity':'moderate'})['dynamic_projection']
    assert [m['weight_lb'] for m in cut['milestones']]==[155.0,150.0,145.0]
    assert cut['milestones'][-1]['calories_to_keep_rate']<cut['milestones'][0]['calories_to_keep_rate']
    assert cut['fixed_calorie_weeks_to_target']==40
    assert cut['fixed_calorie_weeks_to_target']>cut['linear_weeks_to_target']==30.0
    assert cut['equilibrium_weight_lb']==126.9
    # A tiny surplus stalls at equilibrium before a far target, and the
    # projection says so instead of inventing a finish date.
    stall=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':200,
                'height_in':70,'activity':'athlete',
                'gain_rate_lb_week':0.1})['dynamic_projection']
    assert stall['fixed_calorie_weeks_to_target'] is None
    assert stall['equilibrium_weight_lb']==166.1
    assert stall['equilibrium_weight_lb']<200
    # No weight change means no projection, not a fake one.
    same=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':160,
               'height_in':70})['dynamic_projection']
    assert same['milestones']==[] and same['equilibrium_weight_lb'] is None
    assert same['fixed_calorie_weeks_to_target'] is None

def test_rate_assessment_gain_verdicts():
    base={'sex':'male','age':16,'weight_lb':160,'target_lb':175,
          'height_in':70,'activity':'athlete','meals':4}
    # Default balanced rate: 0.35 lb a week at 160 lb is 0.219 percent
    # of body weight a week, a slow and lean gain below the general
    # 0.25 to 0.5 percent range, which is 0.4 to 0.8 lb a week here.
    ra=plan({**base,'gain_rate_lb_week':0.35})['rate_assessment']
    assert ra['planned_rate_lb_week']==0.35
    assert ra['planned_rate_lb_month']==1.52
    assert ra['percent_body_weight_per_week']==0.219
    assert ra['percent_at_target_weight']==0.2
    assert ra['sensible_range_lb_week']==[0.4,0.8]
    assert ra['position']=='below' and ra['verdict']=='Slow and lean gain'
    assert ra['implied_daily_calorie_change']==175
    assert 'not medical advice' in ra['note']
    assert 'Under 18' in ra['note']
    # Half a lb a week at 160 lb lands inside the range, and a tenth
    # of a lb a week is very slow. The same 0.75 lb a week that is
    # fine at 160 lb is fast for a 110 lb person, which is the point
    # of judging the rate as a percent of body weight.
    assert plan({**base,'gain_rate_lb_week':0.5})['rate_assessment']['verdict']==(
        'Within the sensible gain range')
    assert plan({**base,'gain_rate_lb_week':0.1})['rate_assessment']['verdict']==(
        'Very slow gain')
    light=plan({'sex':'female','age':25,'weight_lb':110,'target_lb':120,
                'height_in':64,'gain_rate_lb_week':0.75})['rate_assessment']
    assert light['percent_body_weight_per_week']==0.682
    assert light['sensible_range_lb_week']==[0.28,0.55]
    assert light['position']=='above' and light['verdict']=='Fast gain'
    assert 'Under 18' not in light['note']

def test_rate_assessment_cut_and_maintenance():
    base={'sex':'male','age':16,'weight_lb':160,'height_in':70,
          'activity':'athlete','meals':4}
    # The fixed 0.5 lb a week cut at 160 lb is 0.312 percent a week,
    # slower than the general 0.5 to 1 percent cut range, and the
    # verdict says so without calling it a failure.
    cut=plan({**base,'target_lb':150})['rate_assessment']
    assert cut['planned_rate_lb_week']==-0.5
    assert cut['planned_rate_lb_month']==-2.17
    assert cut['percent_body_weight_per_week']==0.312
    assert cut['sensible_range_lb_week']==[0.8,1.6]
    assert cut['position']=='below'
    assert cut['verdict']=='Slower than the general cut range'
    assert cut['implied_daily_calorie_change']==-250
    # No weight change means no rate to judge, not a fake verdict.
    same=plan({**base,'target_lb':160})['rate_assessment']
    assert same['verdict']=='No change planned'
    assert same['sensible_range_lb_week'] is None
    assert same['position'] is None
    assert same['percent_body_weight_per_week']==0.0

def test_activity_sensitivity_prices_every_level():
    # Default athlete plan is 3349 calories. One activity level down
    # the same plan is 3081 calories and one up it is 3609, with
    # protein and fat held fixed and carbs absorbing the difference,
    # so the one step swing of 268 calories is the size of the
    # activity guess.
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,
                 'height_in':70,'activity':'athlete',
                 'gain_rate_lb_week':0.35,'meals':4})
    sens=result['activity_sensitivity']
    assert sens['chosen_activity']=='athlete'
    assert [level['activity'] for level in sens['levels']]==[
        'sedentary','light','moderate','athlete','very_active']
    assert [level['calories'] for level in sens['levels']]==[
        2549,2821,3081,3349,3609]
    assert [level['maintenance_calories'] for level in sens['levels']]==[
        2379,2643,2907,3172,3436]
    chosen=[level for level in sens['levels'] if level['is_chosen']]
    assert len(chosen)==1 and chosen[0]['calories']==result['calories']
    assert chosen[0]['carbs_g']==result['carbs_g']
    assert chosen[0]['delta_vs_current_plan']==0
    assert sens['one_step_down']['activity']=='moderate'
    assert sens['one_step_down']['delta_vs_current_plan']==-268
    assert sens['one_step_up']['activity']=='very_active'
    assert sens['one_step_up']['delta_vs_current_plan']==260
    assert sens['one_step_swing_calories']==268
    # Every level reconciles with protein and fat held fixed.
    for level in sens['levels']:
        assert (result['protein_g']*4+result['fat_g']*9
                +level['carbs_g']*4)==level['calories']
    assert 'not medical advice' in sens['note']

def test_activity_sensitivity_edges_and_cut():
    base={'sex':'male','age':16,'weight_lb':160,'target_lb':175,
          'height_in':70,'meals':4}
    # The end levels have only one neighbour, never a fake one.
    low=plan({**base,'activity':'sedentary'})['activity_sensitivity']
    assert low['one_step_down'] is None
    assert low['one_step_up']['activity']=='light'
    assert low['one_step_swing_calories']==268
    high=plan({**base,'activity':'very_active'})['activity_sensitivity']
    assert high['one_step_up'] is None
    assert high['one_step_down']['activity']=='athlete'
    assert high['one_step_swing_calories']==264
    # A cut keeps the same deficit at every level, so calories still
    # rise with activity and the chosen level still matches the plan.
    cut=plan({**base,'target_lb':150,'activity':'moderate'})
    sens=cut['activity_sensitivity']
    calories=[level['calories'] for level in sens['levels']]
    assert calories==sorted(calories) and len(set(calories))==5
    chosen=[level for level in sens['levels'] if level['is_chosen']][0]
    assert chosen['calories']==cut['calories']
    assert sens['one_step_swing_calories']>0

def test_weekly_grocery_scale_default_plan():
    # Default plan is 3349 calories with 158 g protein, 470 g carbs,
    # 93 g fat and 47 g fiber a day, so one week is exactly 7 times
    # each reported daily number.
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,
                 'height_in':70,'activity':'athlete',
                 'gain_rate_lb_week':0.35,'meals':4,
                 'training_days_per_week':5})
    wg=result['weekly_grocery']
    assert wg['days']==7
    assert wg['calories']==result['calories']*7==23443
    assert wg['protein_g']==result['protein_g']*7==1106
    assert wg['carbs_g']==result['carbs_g']*7==3290
    assert wg['fat_g']==result['fat_g']*7==651
    assert wg['fiber_g']==result['fiber_water']['fiber_g']*7==329
    # Rough food equivalents from the stated assumptions, for scale
    # only: chicken breast at 31 g protein per 100 g cooked, dry
    # rice at 80 g carbs per 100 g, olive oil at 14 g fat per
    # tablespoon.
    assert wg['assumptions']=={
        'cooked_chicken_breast_protein_g_per_100g':31,
        'dry_rice_carbs_g_per_100g':80,
        'olive_oil_fat_g_per_tablespoon':14}
    assert wg['equivalents']=={
        'cooked_chicken_breast_kg':3.57,
        'cooked_chicken_breast_lb':7.9,
        'dry_rice_kg':4.11,'dry_rice_lb':9.1,
        'olive_oil_tablespoons':46.5,'olive_oil_cups':2.9}
    assert wg['reconciles'] is True
    assert wg['calories']==wg['protein_g']*4+wg['carbs_g']*4+wg['fat_g']*9
    assert 'rough estimates' in wg['note']
    assert 'not a shopping list' in wg['note']
    assert 'not medical advice' in wg['note']

def test_weekly_grocery_scale_cut_and_maintenance():
    base={'sex':'male','age':16,'weight_lb':160,'height_in':70,
          'activity':'athlete','gain_rate_lb_week':0.35,'meals':4}
    gain=plan({**base,'target_lb':175})['weekly_grocery']
    # Zero surplus maintenance still has a real weekly grocery
    # total, smaller than the gain plan, and it still reconciles.
    same=plan({**base,'target_lb':160})
    assert same['surplus_calories']==0
    assert same['weekly_grocery']['calories']==same['calories']*7==22176
    assert same['weekly_grocery']['calories']<gain['calories']
    assert same['weekly_grocery']['reconciles'] is True
    # A cut scales down the same way, with smaller equivalents.
    cut=plan({**base,'target_lb':150})
    assert cut['surplus_calories']<0
    assert cut['weekly_grocery']['calories']==cut['calories']*7==20447
    assert cut['weekly_grocery']['calories']<same['weekly_grocery']['calories']
    assert (cut['weekly_grocery']['equivalents']['dry_rice_kg']
            <gain['equivalents']['dry_rice_kg'])
    # Equivalents always follow the stated assumptions from the
    # weekly grams, whatever the plan shape.
    for result in (same,cut):
        wg=result['weekly_grocery']; eq=wg['equivalents']
        assert eq['cooked_chicken_breast_kg']==round(wg['protein_g']/31*100/1000,2)
        assert eq['dry_rice_kg']==round(wg['carbs_g']/80*100/1000,2)
        assert eq['olive_oil_tablespoons']==round(wg['fat_g']/14,1)
        assert wg['reconciles'] is True

def test_meal_protein_check_default_four_meals():
    # Default plan: 3349 calories and 158 g protein over 4 meals.
    # At 160 lb, about 72.6 kg, the rough 0.4 g per kg per meal
    # target is 29.0 g, and the even protein split gives 40, 40,
    # 39 and 39 g, so every meal clears it by 10 or 11 g.
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,
                 'height_in':70,'activity':'athlete','gain_rate_lb_week':0.35,
                 'meals':4,'training_days_per_week':5})
    check=result['meal_protein_check']
    assert check['target_per_meal_g']==29.0 and check['target_g_per_kg']==0.4
    assert [m['calories'] for m in result['meal_split']['meals']]==[839,976,972,562]
    assert [m['protein_g'] for m in result['meal_split']['meals']]==[40,40,39,39]
    assert [m['protein_gap_g'] for m in result['meal_split']['meals']]==[11.0,11.0,10.0,10.0]
    assert all(m['meets_protein_target'] for m in result['meal_split']['meals'])
    assert check['meals_meeting_target']==4 and check['all_meals_meet_target'] is True
    assert check['smallest_meal_protein_g']==39
    assert check['largest_meal_protein_g']==40
    assert check['extra_protein_needed_g']==0.0
    assert check['protein_for_all_meals_g']==116.1
    assert check['daily_protein_g']==result['protein_g']==158
    assert 'not medical advice' in check['note']
    # The check is a readout: meal calories and protein still add
    # up to the daily totals exactly.
    assert sum(m['calories'] for m in result['meal_split']['meals'])==3349
    assert sum(m['protein_g'] for m in result['meal_split']['meals'])==158
    assert result['meal_split']['reconciles'] is True

def test_meal_protein_check_too_many_meals_spreads_protein_thin():
    base={'sex':'male','age':16,'weight_lb':160,'target_lb':175,
          'height_in':70,'activity':'athlete','gain_rate_lb_week':0.35}
    # Five meals still clears the 29.0 g target at 31 to 32 g a
    # meal. Six meals drops to 26 and 27 g, so no meal meets it,
    # and every meal hitting the target would take 174.2 g of
    # protein, which is 16.2 g more than the 158 g daily total.
    five=plan({**base,'meals':5})['meal_protein_check']
    assert five['meals_meeting_target']==5 and five['extra_protein_needed_g']==0.0
    six_result=plan({**base,'meals':6})
    six=six_result['meal_protein_check']
    assert [m['protein_g'] for m in six_result['meal_split']['meals']]==[27,27,26,26,26,26]
    assert [m['protein_gap_g'] for m in six_result['meal_split']['meals']]==[-2.0,-2.0,-3.0,-3.0,-3.0,-3.0]
    assert six['meals_meeting_target']==0 and six['all_meals_meet_target'] is False
    assert six['smallest_meal_protein_g']==26
    assert six['protein_for_all_meals_g']==174.2
    assert six['extra_protein_needed_g']==16.2
    assert '0 of 6 meals meet' in six['note']
    # One meal is the whole day and clears the target easily, and
    # the target scales with body weight, not with the meal count.
    single=plan({**base,'meals':1})['meal_protein_check']
    assert single['meals_meeting_target']==1 and single['smallest_meal_protein_g']==158
    heavier=plan({**base,'weight_lb':200,'target_lb':210,'meals':4})
    assert heavier['meal_protein_check']['target_per_meal_g']==36.3

def test_leucine_estimate_default_four_meals():
    # Default plan: 158 g protein over 4 meals, 40, 40, 39 and
    # 39 g. At the assumed 8 percent leucine share that is 3.2,
    # 3.2, 3.12 and 3.12 g a meal, 12.64 g a day, and every meal
    # reaches the rough 2.5 g general reference point, which would
    # take 31.25 g of protein a meal at that assumption.
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,
                 'height_in':70,'activity':'athlete','gain_rate_lb_week':0.35,
                 'meals':4,'training_days_per_week':5})
    le=result['leucine_estimate']
    assert [m['leucine_estimate_g']
            for m in result['meal_split']['meals']]==[3.2,3.2,3.12,3.12]
    assert le['assumed_leucine_percent_of_protein']==8.0
    assert le['reference_per_meal_g']==2.5
    assert le['protein_needed_for_reference_g']==31.25
    assert le['daily_leucine_estimate_g']==12.64
    assert le['average_per_meal_g']==3.16
    assert le['smallest_meal_g']==3.12 and le['largest_meal_g']==3.2
    # Source uncertainty is shown, not hidden: at 6.5 to 10 percent
    # the smallest 39 g protein meal could be 2.54 to 3.9 g.
    assert le['smallest_meal_range_g']==[2.54,3.9]
    assert le['meals_at_or_above_reference']==4
    assert le['meals_planned']==4
    assert 'not a requirement' in le['note']
    assert 'not medical advice' in le['note']
    # The estimate is a readout only, daily totals are unchanged.
    assert result['meal_split']['reconciles'] is True
    assert sum(m['protein_g'] for m in result['meal_split']['meals'])==158

def test_leucine_estimate_many_meals_spreads_it_thin():
    base={'sex':'male','age':16,'weight_lb':160,'target_lb':175,
          'height_in':70,'activity':'athlete','gain_rate_lb_week':0.35}
    # Same 158 g daily protein over 8 meals is 19 to 20 g a meal,
    # about 1.52 to 1.6 g leucine at the 8 percent assumption, so
    # no meal reaches the 2.5 g reference point even though the
    # daily estimate is identical to the 4 meal plan.
    eight=plan({**base,'meals':8})
    le=eight['leucine_estimate']
    assert le['daily_leucine_estimate_g']==12.64
    assert le['average_per_meal_g']==1.58
    assert le['smallest_meal_g']==1.52 and le['largest_meal_g']==1.6
    assert le['smallest_meal_range_g']==[1.24,1.9]
    assert le['meals_at_or_above_reference']==0
    assert '0 of 8 meals' in le['note']
    # Five meals at 31 to 32 g protein a meal sit right around the
    # reference point at the stated assumption.
    five=plan({**base,'meals':5})['leucine_estimate']
    assert five['meals_at_or_above_reference']==3
    assert five['average_per_meal_g']==2.53

def test_macro_swaps_default_plan_reconcile():
    # Default plan is 3349 calories, 158 g protein, 470 g carbs,
    # 93 g fat. Every pairwise trade holds calories at 3349.
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,
                 'height_in':70,'activity':'athlete','gain_rate_lb_week':0.35,
                 'meals':4,'training_days_per_week':5})
    swaps=result['macro_swaps']
    assert swaps['calories_held_at']==3349
    assert swaps['feasible_options']==6 and swaps['all_reconcile'] is True
    by_key={o['swap']:o for o in swaps['options']}
    # 100 kcal protein and carbs trade is 25 g each way.
    option=by_key['carbs_to_protein']
    assert (option['protein_g'],option['carbs_g'],option['fat_g'])==(183,445,93)
    assert option['protein_g_per_kg']==2.52
    assert option['protein_percent']==21.9
    # 180 kcal involving fat is 45 g against 20 g, not gram for gram.
    option=by_key['fat_to_carbs']
    assert (option['protein_g'],option['carbs_g'],option['fat_g'])==(158,515,73)
    assert option['carbs_percent']==61.5 and option['fat_percent']==19.6
    for option in swaps['options']:
        assert option['calories']==3349 and option['reconciles'] is True
        assert option['protein_g']*4+option['carbs_g']*4+option['fat_g']*9==3349
    assert 'not a recommendation' in swaps['note']
    assert 'not medical advice' in swaps['note']
    # Readout only: the plan itself is unchanged.
    assert (result['protein_g'],result['carbs_g'],result['fat_g'])==(158,470,93)

def test_macro_swaps_flag_infeasible_trades():
    # A very low calorie plan with 0 g carbs cannot trade carbs
    # away. Those options are flagged, the rest still reconcile.
    result=plan({'sex':'female','age':80,'weight_lb':90,'target_lb':80,
                 'height_in':48,'activity':'sedentary'})
    swaps=result['macro_swaps']
    by_key={o['swap']:o for o in swaps['options']}
    assert result['carbs_g']==0
    assert by_key['carbs_to_protein']['feasible'] is False
    assert by_key['carbs_to_fat']['feasible'] is False
    assert by_key['fat_to_carbs']['feasible'] is True
    assert by_key['fat_to_carbs']['carbs_g']==45
    assert swaps['feasible_options']==4
    assert swaps['all_reconcile'] is True

def test_maintenance_uncertainty_band_default_plan():
    # Default plan: maintenance estimated at 3172 calories, plan at
    # 3349 calories for a planned 0.35 lb a week gain. A plus or
    # minus 10 percent band on maintenance runs 2854 to 3489, so
    # keeping the same surplus across the band takes 3030 to 3660
    # calories, and today's calories imply anything from about
    # 0.99 lb a week gained to 0.28 lb a week lost.
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,
                 'height_in':70,'activity':'athlete',
                 'gain_rate_lb_week':0.35,'meals':4,
                 'training_days_per_week':5})
    band=result['maintenance_uncertainty']
    assert result['calories']==3349 and result['carbs_g']==470
    assert band['assumed_percent']==10
    assert band['maintenance_calories']==3172
    assert band['maintenance_low_calories']==2854
    assert band['maintenance_high_calories']==3489
    assert band['calories_at_low_maintenance']==3030
    assert band['calories_at_high_maintenance']==3660
    assert band['carbs_at_low_maintenance_g']==390
    assert band['carbs_at_high_maintenance_g']==548
    assert band['planned_rate_lb_week']==0.35
    assert band['implied_surplus_at_low_maintenance']==495
    assert band['implied_surplus_at_high_maintenance']==-140
    assert band['implied_rate_at_low_maintenance_lb_week']==0.99
    assert band['implied_rate_at_high_maintenance_lb_week']==-0.28
    assert 'not a confidence interval' in band['note']
    assert 'not medical advice' in band['note']

def test_maintenance_uncertainty_band_cut_and_maintenance():
    base={'sex':'male','age':16,'weight_lb':160,'height_in':70,
          'activity':'athlete','gain_rate_lb_week':0.35,'meals':4,
          'training_days_per_week':5}
    # Cut plan at 2921 calories: if maintenance is really at the
    # low end of the band the cut is actually a small surplus, and
    # at the high end it is a much faster loss than planned.
    cut=plan({**base,'target_lb':150})['maintenance_uncertainty']
    assert cut['planned_rate_lb_week']==-0.5
    assert cut['calories_at_low_maintenance']==2600
    assert cut['calories_at_high_maintenance']==3240
    assert cut['implied_rate_at_low_maintenance_lb_week']==0.13
    assert cut['implied_rate_at_high_maintenance_lb_week']==-1.14
    # Maintenance plan: the band is symmetric around the estimate,
    # so the implied rates straddle zero.
    holding=plan({**base,'target_lb':160})['maintenance_uncertainty']
    assert holding['planned_rate_lb_week']==0
    assert holding['calories_at_low_maintenance']==2850
    assert holding['calories_at_high_maintenance']==3490
    assert holding['implied_rate_at_low_maintenance_lb_week']==0.63
    assert holding['implied_rate_at_high_maintenance_lb_week']==-0.64
    assert holding['maintenance_low_calories']<holding[
        'maintenance_calories']<holding['maintenance_high_calories']

def test_goal_weight_preview_default_gain():
    # Default plan gains 160 to 175 lb on 3349 calories. Maintaining
    # 175 lb is estimated at 3294 maintenance calories, and the
    # preview macros come to 3291 calories: 158 g protein, 460 g
    # carbs, 91 g fat. That is 58 calories under the gaining plan,
    # because the surplus stops even though maintenance rose.
    result=plan({'sex':'male','age':16,'weight_lb':160,'target_lb':175,
                 'height_in':70,'activity':'athlete',
                 'gain_rate_lb_week':0.35,'meals':4})
    gp=result['goal_weight_preview']
    assert result['calories']==3349
    assert gp['target_lb']==175.0 and gp['target_kg']==79.4
    assert gp['maintenance_calories']==3294
    assert gp['maintenance_delta_vs_current']==122
    assert gp['calories']==3291
    assert gp['calories_delta_vs_current_plan']==-58
    assert (gp['protein_g'],gp['carbs_g'],gp['fat_g'])==(158,460,91)
    assert gp['protein_g_per_kg']==1.99
    assert gp['fiber_g']==46 and gp['water_ml']==2800
    assert (gp['protein_delta_g'],gp['carbs_delta_g'],
            gp['fat_delta_g'])==(0,-10,-2)
    assert gp['reconciles'] is True
    assert gp['calories']==gp['protein_g']*4+gp['carbs_g']*4+gp['fat_g']*9
    assert 'not medical advice' in gp['note']

def test_goal_weight_preview_cut_and_maintenance():
    # Cutting 180 to 160 lb: maintaining the goal weight takes more
    # calories than the cut itself, 2411 against 2308, even though
    # maintenance at the lighter weight is lower.
    cut=plan({'sex':'female','age':30,'weight_lb':180,'target_lb':160,
              'height_in':66,'activity':'moderate','meals':3,
              'training_days_per_week':3})
    gp=cut['goal_weight_preview']
    assert cut['calories']==2308
    assert gp['maintenance_calories']==2413
    assert gp['maintenance_delta_vs_current']==-150
    assert gp['calories']==2411
    assert gp['calories_delta_vs_current_plan']==103
    assert (gp['protein_g'],gp['carbs_g'],gp['fat_g'])==(144,308,67)
    assert gp['reconciles'] is True
    # Target equals current weight, so the preview is the plan.
    holding=plan({'sex':'male','age':20,'weight_lb':160,
                  'target_lb':160,'height_in':70,'activity':'athlete'})
    hp=holding['goal_weight_preview']
    assert hp['calories']==holding['calories']==3139
    assert hp['calories_delta_vs_current_plan']==0
    assert hp['maintenance_delta_vs_current']==0
    assert (hp['protein_delta_g'],hp['carbs_delta_g'],
            hp['fat_delta_g'])==(0,0,0)
    assert hp['reconciles'] is True
