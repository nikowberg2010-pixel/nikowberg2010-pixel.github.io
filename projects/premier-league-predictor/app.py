
import json, math, urllib.request, datetime
from flask import Flask, jsonify, request
app=Flask(__name__)
SNAPSHOT_DATE="2026-12-15"
VERSION=17
HOME_EDGE_ELO=65
HOME_GOAL_BASE=1.48
AWAY_GOAL_BASE=1.12
# pos, played, W,D,L, GF, GA, points after Matchweek 15
TEAMS={
"Arsenal":(1,15,10,4,1,25,12,34),"Manchester City":(2,15,8,4,3,30,20,28),"Brighton":(3,15,8,3,4,28,11,27),
"Liverpool":(4,15,7,5,3,21,15,26),"Brentford":(5,15,6,7,2,28,13,25),"Hull City":(6,15,6,6,3,21,14,24),
"Leeds United":(7,15,6,6,3,19,12,24),"Chelsea":(8,15,7,2,6,30,27,23),"Aston Villa":(9,15,5,7,3,27,23,22),
"Newcastle United":(10,15,6,4,5,21,20,22),"Bournemouth":(11,15,6,4,5,21,21,22),"Tottenham Hotspur":(12,15,5,5,5,16,15,20),
"Everton":(13,15,4,6,5,17,21,18),"Nottingham Forest":(14,15,3,6,6,15,20,15),"Coventry City":(15,15,5,0,10,16,33,15),
"Fulham":(16,15,2,7,6,15,20,13),"Sunderland":(17,15,3,4,8,12,23,13),"Ipswich Town":(18,15,3,3,9,18,31,12),
"Manchester United":(19,15,2,5,8,19,32,11),"Crystal Palace":(20,15,3,2,10,20,36,11)}
ALIASES={"Newcastle":"Newcastle United","Leeds":"Leeds United","Brighton and Hove Albion":"Brighton","AFC Bournemouth":"Bournemouth","Spurs":"Tottenham Hotspur","Man City":"Manchester City","Man Utd":"Manchester United","Nott'm Forest":"Nottingham Forest"}
FIXTURES=[("2026-12-19T12:30:00Z","Brentford","Newcastle United"),("2026-12-19T15:00:00Z","Bournemouth","Coventry City"),("2026-12-19T15:00:00Z","Leeds United","Fulham"),("2026-12-19T15:00:00Z","Manchester City","Hull City"),("2026-12-19T17:30:00Z","Liverpool","Tottenham Hotspur"),("2026-12-20T14:00:00Z","Brighton","Ipswich Town"),("2026-12-20T14:00:00Z","Nottingham Forest","Everton"),("2026-12-20T14:00:00Z","Sunderland","Crystal Palace"),("2026-12-20T16:30:00Z","Arsenal","Manchester United"),("2026-12-21T20:00:00Z","Chelsea","Aston Villa")]
LEAGUE_AVG=sum(v[5] for v in TEAMS.values())/sum(v[1] for v in TEAMS.values())
_LOOKUP={k.lower():k for k in TEAMS}
_LOOKUP.update({k.lower():v for k,v in ALIASES.items()})
def canon(n):
 # Case and spacing tolerant lookup, so " man city " and "MAN CITY" work.
 if not isinstance(n,str): return n
 return _LOOKUP.get(" ".join(n.strip().lower().split()),n.strip())
def features(name):
 pos,p,w,d,l,gf,ga,pts=TEAMS[name]
 elo=1500+(pts/p-1.35)*180+(gf-ga)/p*55
 return {"team":name,"position":pos,"played":p,"wins":w,"draws":d,"losses":l,"goals_for":gf,"goals_against":ga,"points":pts,
 "elo":round(elo),"attack":round((gf/p)/LEAGUE_AVG,3),"defence_weakness":round((ga/p)/LEAGUE_AVG,3),"form_points_per_game":round(pts/p,2)}
def poisson(k,lam): return math.exp(-lam)*lam**k/math.factorial(k)
def dixon_coles_adjust(matrix,xg_h,xg_a,rho=-0.08):
 """Dixon-Coles low score correction to the independent Poisson matrix.

 Independent Poisson undercounts 0-0 and 1-1 and overcounts 1-0 and
 0-1, because goals in a real match are not fully independent. The tau
 factors below shift a little probability from the one goal wins to
 the low draws. rho is the classic hand picked value near -0.08, not
 fitted to this snapshot, so this is a modelling correction, not a
 backtested accuracy claim. The matrix is renormalized afterwards.
 """
 out=[row[:] for row in matrix]
 if len(out)>=2 and len(out[0])>=2:
  tau={(0,0):1-xg_h*xg_a*rho,(0,1):1+xg_h*rho,(1,0):1+xg_a*rho,(1,1):1-rho}
  for (i,j),factor in tau.items():
   out[i][j]*=max(0.05,factor)
 total=sum(sum(r) for r in out)
 return [[v/total for v in r] for r in out] if total>0 else out
def goal_markets(matrix):
 """Derived markets from the normalized scoreline matrix.

 These come straight from the Poisson matrix, before the logistic
 blend applied to win draw loss, so they stay internally consistent
 with the top scorelines. Expected points use the matrix win and
 draw probabilities: 3 for a win, 1 for a draw.
 """
 n=len(matrix)
 btts=sum(matrix[i][j] for i in range(1,n) for j in range(1,n))
 over25=sum(matrix[i][j] for i in range(n) for j in range(n) if i+j>=3)
 home_cs=sum(matrix[i][0] for i in range(n)); away_cs=sum(matrix[0][j] for j in range(n))
 ph=sum(matrix[i][j] for i in range(n) for j in range(n) if i>j)
 pd=sum(matrix[i][i] for i in range(n)); pa=max(0.0,1-ph-pd)
 pct=lambda v: round(v*100,1)
 home_by2=sum(matrix[i][j] for i in range(n) for j in range(n) if i-j>=2)
 away_by2=sum(matrix[i][j] for i in range(n) for j in range(n) if j-i>=2)
 one_goal=sum(matrix[i][j] for i in range(n) for j in range(n) if abs(i-j)==1)
 # Draw no bet: win chances conditional on the match not being a
 # draw, so the two sides add to 100. Scoreline spread: entropy of
 # the whole matrix in bits, and the effective number of scorelines
 # it behaves like, so an open match reads wider than a tight one.
 # Both are read off the same matrix, with no accuracy claim.
 dnb_home=ph/(ph+pa) if ph+pa>0 else None
 entropy=-sum(v*math.log2(v) for row in matrix for v in row if v>0)
 top3=sum(sorted((v for row in matrix for v in row),reverse=True)[:3])
 # Double chance covers two of the three results at once, read off
 # the same matrix probabilities, so home or draw plus the matrix
 # away win chance is 100. Like the other markets it sits before
 # the logistic blend on the headline win draw loss percentages.
 return {"home_win_by_2_plus_pct":pct(home_by2),"away_win_by_2_plus_pct":pct(away_by2),
  "one_goal_game_pct":pct(one_goal),
  "draw_no_bet_home_pct":pct(dnb_home) if dnb_home is not None else None,
  "draw_no_bet_away_pct":round(100-pct(dnb_home),1) if dnb_home is not None else None,
  "scoreline_entropy_bits":round(entropy,2),
  "effective_scorelines":round(2**entropy,1),
  "top_3_scorelines_pct":pct(top3),
  "spread_label":"Wide open, many scorelines in play" if entropy>=4.2 else "Fairly open" if entropy>=3.6 else "Tight, few scorelines carry most of the chance",
  "double_chance_home_or_draw_pct":pct(ph+pd),
  "double_chance_away_or_draw_pct":pct(pa+pd),
  "double_chance_home_or_away_pct":pct(ph+pa),
  "both_teams_to_score_pct":pct(btts),"over_2_5_goals_pct":pct(over25),
  "under_2_5_goals_pct":round(100-pct(over25),1),
  "home_clean_sheet_pct":pct(home_cs),"away_clean_sheet_pct":pct(away_cs),
  "home_expected_points":round(3*ph+pd,2),"away_expected_points":round(3*pa+pd,2)}
def _outcome(h,a,elo_diff,base_h,base_a):
 # Expected goals: league base, attack vs defence, Elo tilt. This is the feature model.
 xg_h=base_h*(h["attack"]**.75)*(a["defence_weakness"]**.75)*math.exp(elo_diff/2200)
 xg_a=base_a*(a["attack"]**.75)*(h["defence_weakness"]**.75)*math.exp(-elo_diff/2200)
 xg_h=max(.3,min(3.5,xg_h)); xg_a=max(.3,min(3.5,xg_a))
 matrix=[[poisson(i,xg_h)*poisson(j,xg_a) for j in range(8)] for i in range(8)]
 total=sum(sum(r) for r in matrix); matrix=[[v/total for v in r] for r in matrix]
 matrix=dixon_coles_adjust(matrix,xg_h,xg_a)
 ph=sum(matrix[i][j] for i in range(8) for j in range(8) if i>j)
 pd=sum(matrix[i][i] for i in range(8)); pa=1-ph-pd
 # Logistic blend with manually specified weights. Not trained calibration:
 # there is no backtest behind these weights, so treat percentages as rough.
 lh=1/(1+math.exp(-elo_diff/180)); la=1-lh
 ph,pd,pa=.75*ph+.20*lh+.05*(pd),pd,.75*pa+.20*la+.05*(pd)
 s=ph+pd+pa; ph,pd,pa=ph/s,pd/s,pa/s
 return ph,pd,pa,xg_h,xg_a,matrix
def goal_timing(xg_h,xg_a):
 """First goal and first half timing from the expected goals rates.

 Treats goals as a Poisson process with a constant scoring rate
 across the 90 minutes, split between the teams in proportion to
 their expected goals. That gives the chance the first half stays
 goalless, which side scores first (or nobody does), and the average
 minute of the first goal in matches that have one. Real matches
 score more late than early, so the constant rate is a simplification
 and these are timing estimates from the same hand picked model,
 not measured rates and not betting advice.
 """
 total=xg_h+xg_a
 pct=lambda v: round(v*100,1)
 if total<=0:
  return {"goalless_first_half_pct":100.0,"goal_in_first_half_pct":0.0,
   "first_goal_home_pct":0.0,"first_goal_away_pct":0.0,
   "no_goal_pct":100.0,"expected_first_goal_minute":None,
   "label":"No goals expected in this model, so no first goal timing."}
 no_goal=math.exp(-total)
 first_home=(xg_h/total)*(1-no_goal); first_away=(xg_a/total)*(1-no_goal)
 goalless_half=math.exp(-total/2)
 rate=total/90.0
 # Mean of an exponential waiting time cut off at 90 minutes,
 # conditional on the first goal arriving inside the match.
 mean_first=1/rate-90*no_goal/(1-no_goal)
 return {"goalless_first_half_pct":pct(goalless_half),
  "goal_in_first_half_pct":round(100-pct(goalless_half),1),
  "first_goal_home_pct":pct(first_home),
  "first_goal_away_pct":pct(first_away),
  "no_goal_pct":round(100-pct(first_home)-pct(first_away),1),
  "expected_first_goal_minute":round(mean_first),
  "label":f"First goal: home {pct(first_home)} percent, away {pct(first_away)} percent, no goal {round(100-pct(first_home)-pct(first_away),1)} percent. Goalless first half {pct(goalless_half)} percent. When a goal comes, the model puts the first one around minute {round(mean_first)} on average, assuming a constant scoring rate."}
def half_time_full_time(xg_h,xg_a):
 """Half time state and how it turns into the full time result.

 Splits each side expected goals evenly between the halves and
 treats the halves as independent Poisson counts, then walks every
 first half score into every second half score. That gives the
 chance each side leads at half time, the nine half time to full
 time paths (home lead to home win, draw to away win, and so on),
 how often a side trailing at half time still wins, and how often
 a half time lead fails to become a win. Real matches score more
 late than early and a leading side often sits back, so equal
 independent halves are a stated simplification on top of the same
 hand picked model. No Dixon-Coles or logistic blend here, so the
 full time split inside this readout can differ slightly from the
 headline percentages. Not betting advice.
 """
 if not (math.isfinite(xg_h) and math.isfinite(xg_a)) or xg_h<0 or xg_a<0:
  raise ValueError('Expected goals must be finite and at or above zero.')
 def half_matrix():
  m=[[poisson(i,xg_h/2)*poisson(j,xg_a/2) for j in range(7)] for i in range(7)]
  total=sum(sum(r) for r in m)
  return [[v/total for v in r] for r in m]
 half=half_matrix()
 names=('home','draw','away')
 state=lambda i,j: 0 if i>j else 1 if i==j else 2
 combos={f"{a}_{b}":0.0 for a in names for b in names}
 ht=[0.0,0.0,0.0]
 for i in range(7):
  for j in range(7):
   ht[state(i,j)]+=half[i][j]
   for k in range(7):
    for l in range(7):
     combos[f"{names[state(i,j)]}_{names[state(i+k,j+l)]}"]+=half[i][j]*half[k][l]
 pct=lambda v: round(v*100,1)
 best=max(((half[i][j],i,j) for i in range(7) for j in range(7)))
 comeback=combos['home_away']+combos['away_home']
 lead_lost=(combos['home_draw']+combos['home_away']
            +combos['away_draw']+combos['away_home'])
 return {"half_time_home_lead_pct":pct(ht[0]),
  "half_time_draw_pct":pct(ht[1]),
  "half_time_away_lead_pct":round(100-pct(ht[0])-pct(ht[1]),1),
  "most_likely_half_time_score":f"{best[1]}-{best[2]}",
  "most_likely_half_time_score_pct":pct(best[0]),
  "paths_pct":{k:pct(v) for k,v in combos.items()},
  "comeback_win_pct":pct(comeback),
  "half_time_lead_not_won_pct":pct(lead_lost),
  "label":f"Half time: home lead {pct(ht[0])} percent, level {pct(ht[1])} percent, away lead {round(100-pct(ht[0])-pct(ht[1]),1)} percent, most likely {best[1]}-{best[2]}. A side trailing at half time still wins {pct(comeback)} percent of the time in this model, and a half time lead fails to become a win {pct(lead_lost)} percent of the time, assuming equal independent halves."}
def goal_difference_distribution(matrix):
 """Full distribution of the final goal margin, from the matrix.

 Win by two or more is already a market above, but it hides the
 shape: a side can be likeliest to win by exactly one while still
 carrying a real chance of winning by three or more, and the draw
 bucket sits between the two one goal buckets. This buckets every
 scoreline by home goals minus away goals (home by 3 or more, home
 by 2, home by 1, draw, away by 1, away by 2, away by 3 or more),
 and reports the expected goal difference (the probability weighted
 mean margin), the single most likely margin, and the chance the
 match is decided by one goal or drawn, which is how tight the
 model expects it to be. Read off the same Dixon-Coles corrected
 matrix as the other markets, before the logistic blend, and the
 matrix stops at 7 goals a side, so the 3 or more buckets are
 slightly understated for very open matches. Bucket percentages
 are adjusted on the largest bucket so they add to exactly 100.
 No accuracy claim, not betting advice.
 """
 if not matrix or not matrix[0]:
  raise ValueError('Scoreline matrix must not be empty.')
 keys=('home_by_3_plus','home_by_2','home_by_1','draw',
       'away_by_1','away_by_2','away_by_3_plus')
 raw={k:0.0 for k in keys}
 margins={}
 expected=0.0
 for i,row in enumerate(matrix):
  for j,v in enumerate(row):
   margin=i-j
   margins[margin]=margins.get(margin,0.0)+v
   expected+=margin*v
   key=('home_by_3_plus' if margin>=3 else 'home_by_2' if margin==2
        else 'home_by_1' if margin==1 else 'draw' if margin==0
        else 'away_by_1' if margin==-1 else 'away_by_2' if margin==-2
        else 'away_by_3_plus')
   raw[key]+=v
 pct=lambda v: round(v*100,1)
 dist={k:pct(raw[k]) for k in keys}
 # Rounding seven buckets can drift off 100, so the largest bucket
 # absorbs the residual, the same trick the headline split uses.
 biggest=max(keys,key=lambda k: raw[k])
 dist[biggest]=round(dist[biggest]+100.0-sum(dist.values()),1)
 best_margin=max(margins,key=lambda m: margins[m])
 tight=raw['home_by_1']+raw['draw']+raw['away_by_1']
 margin_name=(f"home by {best_margin}" if best_margin>0
              else f"away by {-best_margin}" if best_margin<0 else "a draw")
 return {"distribution_pct":dist,
  "expected_goal_difference":round(expected,2),
  "most_likely_margin":best_margin,
  "most_likely_margin_pct":pct(margins[best_margin]),
  "decided_by_one_or_drawn_pct":pct(tight),
  "label":f"Goal difference: expected margin {round(expected,2):+.2f} goals for the home side, most likely margin is {margin_name} at {pct(margins[best_margin])} percent. Home by 3 or more {dist['home_by_3_plus']} percent, away by 3 or more {dist['away_by_3_plus']} percent, and {pct(tight)} percent of the chance sits in a draw or a one goal game."}
def total_goals_distribution(matrix):
 """Full distribution of total goals in the match, from the matrix.

 Over and under 2.5 goals is already a market above, but one line
 hides the shape: two matches can share an over 2.5 chance while
 one is mostly 2 or 3 goal games and the other swings between 0
 and 5. This buckets every scoreline by home plus away goals (0,
 1, 2, 3, 4, and 5 or more), and reports the expected total, the
 single most likely total, and the low scoring (0 or 1 goal) and
 high scoring (4 or more) shares. First goal timing and clean
 sheet chances already exist elsewhere in this model, so this is
 the remaining shape readout. Read off the same Dixon-Coles
 corrected matrix as the other markets, before the logistic
 blend, and the matrix stops at 7 goals a side, so the 5 or more
 bucket is slightly understated for very open matches. Bucket
 percentages are adjusted on the largest bucket so they add to
 exactly 100. No accuracy claim, not betting advice.
 """
 if not matrix or not matrix[0]:
  raise ValueError('Scoreline matrix must not be empty.')
 keys=('0','1','2','3','4','5_plus')
 raw={k:0.0 for k in keys}
 totals={}
 expected=0.0
 for i,row in enumerate(matrix):
  for j,v in enumerate(row):
   total=i+j
   totals[total]=totals.get(total,0.0)+v
   expected+=total*v
   raw['5_plus' if total>=5 else str(total)]+=v
 pct=lambda v: round(v*100,1)
 dist={k:pct(raw[k]) for k in keys}
 biggest=max(keys,key=lambda k: raw[k])
 dist[biggest]=round(dist[biggest]+100.0-sum(dist.values()),1)
 best_total=max(totals,key=lambda t: totals[t])
 # For totals under 5 the bucket is the exact total, so report the
 # bucket percentage and the label matches the distribution.
 best_pct=dist[str(best_total)] if best_total<5 else pct(totals[best_total])
 low=raw['0']+raw['1']; high=raw['4']+raw['5_plus']
 return {"distribution_pct":dist,
  "expected_total_goals":round(expected,2),
  "most_likely_total":best_total,
  "most_likely_total_pct":best_pct,
  "low_scoring_0_or_1_pct":pct(low),
  "high_scoring_4_plus_pct":pct(high),
  "label":f"Total goals: expected {round(expected,2):.2f} goals in the match, most likely total is {best_total} at {best_pct} percent. Low scoring (0 or 1 goal) {pct(low)} percent, 5 or more goals {dist['5_plus']} percent, and 4 or more goals {pct(high)} percent."}
def result_type_breakdown(matrix):
 """Result type breakdown, splitting wins and draws by clean sheets.

 Headline win draw loss and both teams to score each hide a split
 that matters for reading a match: a home win can be a shutout or a
 shootout, and a draw can be goalless or a score draw. This buckets
 every scoreline into home win to nil, home win conceding, goalless
 draw, score draw, away win conceding, and away win to nil, which
 add to exactly 100 percent, and reports the single most likely
 result type plus the shutout win share for each side. Read off the
 same Dixon-Coles corrected matrix as the other markets, before the
 logistic blend, so the win and draw totals here can differ
 slightly from the headline percentages. No accuracy claim, not
 betting advice.
 """
 if not matrix or not matrix[0]:
  raise ValueError('Scoreline matrix must not be empty.')
 keys=('home_win_to_nil','home_win_conceding','goalless_draw',
       'score_draw','away_win_conceding','away_win_to_nil')
 raw={k:0.0 for k in keys}
 for i,row in enumerate(matrix):
  for j,v in enumerate(row):
   if i>j:
    key='home_win_to_nil' if j==0 else 'home_win_conceding'
   elif i<j:
    key='away_win_to_nil' if i==0 else 'away_win_conceding'
   else:
    key='goalless_draw' if i==0 else 'score_draw'
   raw[key]+=v
 pct=lambda v: round(v*100,1)
 dist={k:pct(raw[k]) for k in keys}
 biggest=max(keys,key=lambda k: raw[k])
 dist[biggest]=round(dist[biggest]+100.0-sum(dist.values()),1)
 names={'home_win_to_nil':'a home win to nil',
  'home_win_conceding':'a home win conceding',
  'goalless_draw':'a goalless draw','score_draw':'a score draw',
  'away_win_conceding':'an away win conceding',
  'away_win_to_nil':'an away win to nil'}
 return {"distribution_pct":dist,
  "most_likely_result_type":biggest,
  "most_likely_result_type_pct":dist[biggest],
  "shutout_win_pct":pct(raw['home_win_to_nil']+raw['away_win_to_nil']),
  "label":f"Result type: most likely is {names[biggest]} at {dist[biggest]} percent. Home win to nil {dist['home_win_to_nil']} percent, home win conceding {dist['home_win_conceding']} percent, goalless draw {dist['goalless_draw']} percent, score draw {dist['score_draw']} percent, away win conceding {dist['away_win_conceding']} percent, away win to nil {dist['away_win_to_nil']} percent."}
def lead_path(matrix):
 """Who leads at some point, not just who wins at full time.

 Headline win draw loss and half time paths hide whether a win was
 wire to wire or came from behind. Given a final score, every goal
 order is treated as equally likely, which is what a constant rate
 Poisson process implies, and all orders are counted exactly: a
 2-1 final has three orders, and only the one starting with an away
 goal has the home side trailing. Weighting those fractions by the
 Dixon-Coles corrected scoreline matrix gives how often each side
 ever trails, how often both sides lead at some point, how often a
 win comes from behind, and how often a win is wire to wire (ahead
 after the first goal and never level or behind again). Goal order
 in real matches is not random, leading sides sit back and trailing
 sides push, so this is a stated simplification on the same hand
 picked model, before the logistic blend. No accuracy claim, not
 betting advice.
 """
 if not matrix or not matrix[0]:
  raise ValueError('Scoreline matrix must not be empty.')
 def order_fractions(home_goals,away_goals):
  # Count goal orders by (home led, away led, ever level after a goal)
  # flags at each intermediate score. Each complete order counts once.
  states={(0,0,False,False,False):1}
  for _ in range(home_goals+away_goals):
   nxt={}
   for (h,a,hl,al,lv),count in states.items():
    for nh,na in ((h+1,a),(h,a+1)):
     if nh>home_goals or na>away_goals: continue
     key=(nh,na,hl or nh>na,al or na>nh,lv or nh==na)
     nxt[key]=nxt.get(key,0)+count
   states=nxt
  total=sum(states.values()) or 1
  frac=lambda pred: sum(c for k,c in states.items() if pred(k))/total
  return {
   'home_trailed':frac(lambda k:k[3]),
   'away_trailed':frac(lambda k:k[2]),
   'both_led':frac(lambda k:k[2] and k[3]),
   'home_wire':frac(lambda k:k[2] and not k[3] and not k[4])
     if home_goals>away_goals else 0.0,
   'away_wire':frac(lambda k:k[3] and not k[2] and not k[4])
     if away_goals>home_goals else 0.0}
 totals={k:0.0 for k in ('home_trailed','away_trailed','both_led',
                         'home_wire','away_wire','home_from_behind',
                         'away_from_behind')}
 for i,row in enumerate(matrix):
  for j,v in enumerate(row):
   if not v: continue
   f=order_fractions(i,j)
   for k in ('home_trailed','away_trailed','both_led',
             'home_wire','away_wire'):
    totals[k]+=v*f[k]
   if i>j: totals['home_from_behind']+=v*f['home_trailed']
   if j>i: totals['away_from_behind']+=v*f['away_trailed']
 pct=lambda v: round(v*100,1)
 return {"home_ever_trails_pct":pct(totals['home_trailed']),
  "away_ever_trails_pct":pct(totals['away_trailed']),
  "both_sides_lead_pct":pct(totals['both_led']),
  "home_win_from_behind_pct":pct(totals['home_from_behind']),
  "away_win_from_behind_pct":pct(totals['away_from_behind']),
  "home_wire_to_wire_win_pct":pct(totals['home_wire']),
  "away_wire_to_wire_win_pct":pct(totals['away_wire']),
  "label":f"Lead path: home side trails at some point {pct(totals['home_trailed'])} percent of the time, away side {pct(totals['away_trailed'])} percent, and both sides lead at some point {pct(totals['both_led'])} percent. A home win from behind is {pct(totals['home_from_behind'])} percent against a wire to wire home win at {pct(totals['home_wire'])} percent, treating every goal order for a final score as equally likely."}

def first_goal_conversion(matrix):
 """What scoring first is worth, conditional on who gets it.

 Goal timing already says who scores first, and lead path says who
 ever trails, but neither answers the follow up: given the home
 side scores first, how often does it actually win, draw, or still
 lose, and the same for the away side. Given a final score i-j,
 every goal order is treated as equally likely (the constant rate
 Poisson assumption lead path uses), so the home side scored first
 in a fraction i/(i+j) of those matches. Weighting those fractions
 by the Dixon-Coles corrected matrix gives the joint chances, and
 dividing by who scores first gives the conditional win draw loss
 split and expected points for each side after scoring first, plus
 how often the first scorer wins at all. Real goal order is not
 random, leading sides sit back and trailing sides push, and the
 matrix stops at 7 goals a side, so this is a stated simplification
 read before the logistic blend. The who scores first shares here
 come from the matrix, so they can differ slightly from the goal
 timing readout, which works straight from expected goals. No
 accuracy claim, not betting advice.
 """
 if not matrix or not matrix[0]:
  raise ValueError('Scoreline matrix must not be empty.')
 # Joint buckets keyed by (first scorer, result from home view).
 joint={k:0.0 for k in ('home_home','home_draw','home_away',
                        'away_home','away_draw','away_away')}
 no_goal=0.0
 for i,row in enumerate(matrix):
  for j,v in enumerate(row):
   if not v: continue
   if i+j==0:
    no_goal+=v; continue
   result='home' if i>j else 'draw' if i==j else 'away'
   joint[f'home_{result}']+=v*i/(i+j)
   joint[f'away_{result}']+=v*j/(i+j)
 pct=lambda v: round(v*100,1)
 def conditional(first):
  total=sum(joint[f'{first}_{r}'] for r in ('home','draw','away'))
  if total<=0:
   return {'win_pct':None,'draw_pct':None,'loss_pct':None,
           'expected_points':None}
  # Win and loss are from the first scorer point of view.
  win=joint[f'{first}_{first}']/total
  draw=joint[f'{first}_draw']/total
  other='away' if first=='home' else 'home'
  loss=joint[f'{first}_{other}']/total
  split={'win_pct':pct(win),'draw_pct':pct(draw),'loss_pct':pct(loss)}
  biggest=max(split,key=lambda k: split[k])
  split[biggest]=round(split[biggest]+100.0-sum(split.values()),1)
  split['expected_points']=round(3*win+draw,2)
  return split
 home_first=sum(joint[f'home_{r}'] for r in ('home','draw','away'))
 away_first=sum(joint[f'away_{r}'] for r in ('home','draw','away'))
 scorer_wins=(joint['home_home']+joint['away_away'])
 any_goal=home_first+away_first
 first_wins_pct=pct(scorer_wins/any_goal) if any_goal>0 else None
 home_cond=conditional('home'); away_cond=conditional('away')
 if first_wins_pct is None:
  label=("First goal conversion: no goals in this matrix, so there "
         "is no first scorer to convert.")
 else:
  label=(f"First goal conversion: the side scoring first wins "
   f"{first_wins_pct} percent of the time and fails to win "
   f"{round(100-first_wins_pct,1)} percent. If the home side scores "
   f"first it wins {home_cond['win_pct']} percent, draws "
   f"{home_cond['draw_pct']} percent, and still loses "
   f"{home_cond['loss_pct']} percent ({home_cond['expected_points']} "
   f"expected points). If the away side scores first it wins "
   f"{away_cond['win_pct']} percent, draws {away_cond['draw_pct']} "
   f"percent, and still loses {away_cond['loss_pct']} percent "
   f"({away_cond['expected_points']} expected points), treating "
   f"every goal order for a final score as equally likely.")
 return {"home_scores_first_pct":pct(home_first),
  "away_scores_first_pct":pct(away_first),
  "no_goal_pct":pct(no_goal),
  "first_scorer_wins_pct":first_wins_pct,
  "first_scorer_fails_to_win_pct":(round(100-first_wins_pct,1)
    if first_wins_pct is not None else None),
  "if_home_scores_first":home_cond,
  "if_away_scores_first":away_cond,
  "label":label}
def two_goal_lead(matrix):
 """How safe a two goal lead is, and how often it is thrown away.

 First goal conversion (v14) covers scoring first and lead path
 (v13) covers ever trailing, but neither covers the cushion fans
 actually relax about: getting two goals clear. Given a final
 score, every goal order is treated as equally likely (the
 constant rate Poisson assumption lead path uses) and all orders
 are counted exactly, tracking whether each side ever led by two
 or more. Weighting those fractions by the Dixon-Coles corrected
 matrix gives how often each side gets two clear, and dividing
 the joint chances by that gives the conditional win draw loss
 split and expected points from two clear, plus how often a side
 that trailed by two still avoids defeat. A side can lead by two,
 lose the lead, and lead by two again in one match; it still
 counts once, since the question is whether it ever got there.
 Real goal order is not random, a side two up often sits back and
 the trailing side pushes, and the matrix stops at 7 goals a
 side, so this is a stated simplification read before the
 logistic blend. No accuracy claim, not betting advice.
 """
 if not matrix or not matrix[0]:
  raise ValueError('Scoreline matrix must not be empty.')
 def order_fractions(home_goals,away_goals):
  # Count goal orders by (home led by two, away led by two) flags
  # at each intermediate score. Each complete order counts once.
  states={(0,0,False,False):1}
  for _ in range(home_goals+away_goals):
   nxt={}
   for (h,a,h2,a2),count in states.items():
    for nh,na in ((h+1,a),(h,a+1)):
     if nh>home_goals or na>away_goals: continue
     key=(nh,na,h2 or nh-na>=2,a2 or na-nh>=2)
     nxt[key]=nxt.get(key,0)+count
   states=nxt
  total=sum(states.values()) or 1
  frac=lambda pred: sum(c for k,c in states.items() if pred(k))/total
  return {'home_two':frac(lambda k:k[2]),
          'away_two':frac(lambda k:k[3])}
 # Joint buckets keyed by (side two clear, result from home view).
 joint={k:0.0 for k in ('home_home','home_draw','home_away',
                        'away_home','away_draw','away_away')}
 for i,row in enumerate(matrix):
  for j,v in enumerate(row):
   if not v: continue
   f=order_fractions(i,j)
   result='home' if i>j else 'draw' if i==j else 'away'
   joint[f'home_{result}']+=v*f['home_two']
   joint[f'away_{result}']+=v*f['away_two']
 pct=lambda v: round(v*100,1)
 def conditional(side):
  total=sum(joint[f'{side}_{r}'] for r in ('home','draw','away'))
  if total<=0:
   return {'win_pct':None,'draw_pct':None,'loss_pct':None,
           'expected_points':None,'fails_to_win_pct':None}
  # Win and loss are from the side that got two clear.
  win=joint[f'{side}_{side}']/total
  draw=joint[f'{side}_draw']/total
  other='away' if side=='home' else 'home'
  loss=joint[f'{side}_{other}']/total
  split={'win_pct':pct(win),'draw_pct':pct(draw),'loss_pct':pct(loss)}
  biggest=max(split,key=lambda k: split[k])
  split[biggest]=round(split[biggest]+100.0-sum(split.values()),1)
  split['expected_points']=round(3*win+draw,2)
  split['fails_to_win_pct']=round(100-split['win_pct'],1)
  return split
 home_two=sum(joint[f'home_{r}'] for r in ('home','draw','away'))
 away_two=sum(joint[f'away_{r}'] for r in ('home','draw','away'))
 home_cond=conditional('home'); away_cond=conditional('away')
 # Rescue: trailed by two (the other side got two clear) and still
 # avoided defeat, as a share of all matches.
 home_rescue=joint['away_draw']+joint['away_home']
 away_rescue=joint['home_draw']+joint['home_away']
 if home_cond['win_pct'] is None and away_cond['win_pct'] is None:
  label=("Two goal lead: neither side ever gets two goals clear "
         "in this matrix, so there is no cushion to convert.")
 else:
  def side_text(name,share,cond):
   if cond['win_pct'] is None:
    return f"the {name} side never gets two clear"
   return (f"the {name} side gets two clear {pct(share)} percent "
    f"of the time and from there wins {cond['win_pct']} percent, "
    f"draws {cond['draw_pct']} percent, and still loses "
    f"{cond['loss_pct']} percent ({cond['expected_points']} "
    f"expected points)")
  label=(f"Two goal lead: {side_text('home',home_two,home_cond)}, "
   f"while {side_text('away',away_two,away_cond)}. A side that "
   f"trails by two still avoids defeat in "
   f"{pct(home_rescue+away_rescue)} percent of matches, treating "
   f"every goal order for a final score as equally likely.")
 return {"home_leads_by_two_pct":pct(home_two),
  "away_leads_by_two_pct":pct(away_two),
  "if_home_leads_by_two":home_cond,
  "if_away_leads_by_two":away_cond,
  "home_rescue_from_two_down_pct":pct(home_rescue),
  "away_rescue_from_two_down_pct":pct(away_rescue),
  "label":label}
def late_swing(xg_h,xg_a):
 """How much the last 15 minutes can still change the result.

 Half time to full time (v9) splits the match at the break and
 goal timing (v8) covers the first goal, but neither answers the
 late question: with 15 minutes left, how often is the match
 still level, how often does the result category change after
 minute 75, and how often is that a late equalizer, a late
 winner from level, or a lead overturned outright. Expected
 goals are split by time, five sixths before minute 75 and one
 sixth after, and the two periods are treated as independent
 Poisson counts, the same constant rate simplification as goal
 timing. Real matches score more late than early and a leading
 side often sits back while the trailing side pushes, so this
 likely understates late swings. No Dixon-Coles or logistic
 blend here, so its full time split can differ slightly from
 the headline percentages. No accuracy claim, not betting advice.
 """
 if not (math.isfinite(xg_h) and math.isfinite(xg_a)) or xg_h<0 or xg_a<0:
  raise ValueError('Expected goals must be finite and at or above zero.')
 def period_matrix(share,cap):
  m=[[poisson(i,xg_h*share)*poisson(j,xg_a*share)
      for j in range(cap)] for i in range(cap)]
  total=sum(sum(r) for r in m)
  return [[v/total for v in r] for r in m]
 early=period_matrix(75/90,8)
 late=period_matrix(15/90,6)
 state=lambda i,j: 0 if i>j else 1 if i==j else 2
 at75=[0.0,0.0,0.0]
 change=equalizer=late_winner=overturned=0.0
 leader_holds=[0.0,0.0]  # home lead at 75 won, away lead at 75 won
 goal_after=1.0-late[0][0]
 for i in range(8):
  for j in range(8):
   before=state(i,j); at75[before]+=early[i][j]
   for k in range(6):
    for l in range(6):
     prob=early[i][j]*late[k][l]
     after=state(i+k,j+l)
     if after==before:
      if before==0: leader_holds[0]+=prob
      elif before==2: leader_holds[1]+=prob
      continue
     change+=prob
     if before!=1 and after==1: equalizer+=prob
     elif before==1: late_winner+=prob
     else: overturned+=prob
 pct=lambda v: round(v*100,1)
 def hold_pct(side):
  return pct(leader_holds[side]/at75[side*2]) if at75[side*2]>0 else None
 home_hold=hold_pct(0); away_hold=hold_pct(1)
 label=(f"Late swing: at minute 75 the home side leads "
  f"{pct(at75[0])} percent of the time, it is level "
  f"{pct(at75[1])} percent, and the away side leads "
  f"{round(100-pct(at75[0])-pct(at75[1]),1)} percent. The result "
  f"still changes after minute 75 in {pct(change)} percent of "
  f"matches: a late equalizer {pct(equalizer)} percent, a late "
  f"winner from level {pct(late_winner)} percent, and a lead "
  f"overturned outright {pct(overturned)} percent, with a goal "
  f"in the last 15 minutes {pct(goal_after)} percent of the "
  f"time, assuming a constant scoring rate.")
 return {"home_lead_at_75_pct":pct(at75[0]),
  "level_at_75_pct":pct(at75[1]),
  "away_lead_at_75_pct":round(100-pct(at75[0])-pct(at75[1]),1),
  "goal_after_75_pct":pct(goal_after),
  "result_changes_after_75_pct":pct(change),
  "late_equalizer_pct":pct(equalizer),
  "late_winner_from_level_pct":pct(late_winner),
  "lead_overturned_after_75_pct":pct(overturned),
  "leader_at_75_fails_to_win_pct":pct(equalizer+overturned),
  "home_lead_at_75_holds_pct":home_hold,
  "away_lead_at_75_holds_pct":away_hold,
  "label":label}
def equalizer_path(matrix):
 """How often somebody has to drag the match level.

 Lead path (v13) says who ever trails and first goal conversion
 (v14) says what scoring first is worth, but neither counts the
 equalizers themselves: how often at least one goal brings the
 trailing side level, how many equalizing goals a match carries
 on average, how often there are two or more, the back and forth
 matches, and given an equalizer happens, how the match ends. Given a final score, every
 goal order counts as equally likely and all orders are counted
 exactly, tracking how many equalizers each order contains and
 who scored them. A goal is an equalizer only when it makes the
 score level after a side was trailing, so the opener at 0-0 and
 a go ahead goal from level do not count. Weighting by the
 Dixon-Coles corrected matrix, before the logistic blend. Real
 goal order is not random, a trailing side pushes harder, so
 equal orders are a stated simplification. No accuracy claim,
 not betting advice.
 """
 if not matrix or not matrix[0]:
  raise ValueError('Scoreline matrix must not be empty.')
 def order_stats(home_goals,away_goals):
  # Count orders by (home equalizers, away equalizers) so far.
  states={(0,0,0,0):1}
  for _ in range(home_goals+away_goals):
   nxt={}
   for (h,a,he,ae),count in states.items():
    for nh,na in ((h+1,a),(h,a+1)):
     if nh>home_goals or na>away_goals: continue
     nhe=he+(1 if nh==na and nh>h else 0)
     nae=ae+(1 if nh==na and na>a else 0)
     key=(nh,na,nhe,nae)
     nxt[key]=nxt.get(key,0)+count
   states=nxt
  total=sum(states.values()) or 1
  share=lambda pred: sum(c for k,c in states.items() if pred(k))/total
  mean=lambda idx: sum(k[idx]*c for k,c in states.items())/total
  return {'any':share(lambda k:k[2]+k[3]>=1),
   'two_plus':share(lambda k:k[2]+k[3]>=2),
   'expected':mean(2)+mean(3)}
 totals={k:0.0 for k in ('any','two_plus','expected',
                         'eq_home_win','eq_draw','eq_away_win')}
 for i,row in enumerate(matrix):
  for j,v in enumerate(row):
   if not v: continue
   f=order_stats(i,j)
   for k in ('any','two_plus','expected'): totals[k]+=v*f[k]
   outcome=('eq_home_win' if i>j else 'eq_draw' if i==j
            else 'eq_away_win')
   totals[outcome]+=v*f['any']
 pct=lambda v: round(v*100,1)
 def cond(key):
  return pct(totals[key]/totals['any']) if totals['any']>0 else None
 label=(f"Equalizer path: at least one equalizing goal "
  f"{pct(totals['any'])} percent of the time, two or more "
  f"{pct(totals['two_plus'])} percent, with "
  f"{round(totals['expected'],2)} equalizers expected per match. "
  + (f"When an equalizer happens it ends a home win "
     f"{cond('eq_home_win')} percent, a draw {cond('eq_draw')} "
     f"percent, and an away win {cond('eq_away_win')} percent, "
     if totals['any']>0 else "No equalizer is possible here, ")
  + f"treating every goal order for a final score as equally "
  f"likely.")
 return {"any_equalizer_pct":pct(totals['any']),
  "exactly_one_equalizer_pct":round(pct(totals['any'])
   -pct(totals['two_plus']),1),
  "two_or_more_equalizers_pct":pct(totals['two_plus']),
  "expected_equalizers":round(totals['expected'],2),
  "if_equalizer_home_win_pct":cond('eq_home_win'),
  "if_equalizer_draw_pct":cond('eq_draw'),
  "if_equalizer_away_win_pct":cond('eq_away_win'),
  "label":label}

def home_advantage_sensitivity(home,away):
 """What the home edge is worth in this model, as a neutral venue rerun.

 The same fixture is run again with the 65 point Elo home edge removed
 and both goal bases set to their geometric mean, so neither side gets
 the home scoring base. The gap between the two home win percentages
 is the size of the home advantage assumption for this pairing. It is
 a sensitivity readout on a hand picked assumption, not a measured
 home advantage and not an accuracy claim.
 """
 home,away=canon(home),canon(away)
 if home==away: raise ValueError('A team cannot play itself.')
 h,a=features(home),features(away)
 ph,pd,pa,xg_h,xg_a,_=_outcome(h,a,(h["elo"]+HOME_EDGE_ELO)-a["elo"],HOME_GOAL_BASE,AWAY_GOAL_BASE)
 neutral_base=math.sqrt(HOME_GOAL_BASE*AWAY_GOAL_BASE)
 nph,npd,npa,nxg_h,nxg_a,_=_outcome(h,a,h["elo"]-a["elo"],neutral_base,neutral_base)
 pct=lambda v: round(v*100,1)
 return {"home_edge_elo":HOME_EDGE_ELO,
  "neutral_home_win_pct":pct(nph),"neutral_draw_pct":pct(npd),
  "neutral_away_win_pct":round(100-pct(nph)-pct(npd),1),
  "neutral_home_xg":round(nxg_h,2),"neutral_away_xg":round(nxg_a,2),
  "home_win_pct_gain_from_home_edge":round(pct(ph)-pct(nph),1),
  "label":f"Home edge is worth {round(pct(ph)-pct(nph),1)} percentage points of home win chance in this model. At a neutral venue the same model reads {pct(nph)} percent home, {pct(npd)} percent draw, {round(100-pct(nph)-pct(npd),1)} percent away."}
def predict(home,away):
 home,away=canon(home),canon(away)
 if home==away: raise ValueError('A team cannot play itself.')
 h,a=features(home),features(away)
 elo_diff=(h["elo"]+HOME_EDGE_ELO)-a["elo"]  # home advantage
 ph,pd,pa,xg_h,xg_a,matrix=_outcome(h,a,elo_diff,HOME_GOAL_BASE,AWAY_GOAL_BASE)
 best=max(((matrix[i][j],i,j) for i in range(8) for j in range(8)))
 top=sorted(((matrix[i][j],f"{i}-{j}") for i in range(8) for j in range(8)),reverse=True)[:3]
 conf="High" if max(ph,pd,pa)>.62 else "Medium" if max(ph,pd,pa)>.48 else "Low"
 return {"home":home,"away":away,"home_win_pct":round(ph*100,1),"draw_pct":round(pd*100,1),"away_win_pct":round(100-round(ph*100,1)-round(pd*100,1),1),
 "home_xg":round(xg_h,2),"away_xg":round(xg_a,2),"most_likely_score":f"{best[1]}-{best[2]}","most_likely_score_pct":round(best[0]*100,1),
 "top_scores":[{"score":s,"pct":round(v*100,1)} for v,s in top],"confidence":conf,"markets":goal_markets(matrix),
 "home_advantage":home_advantage_sensitivity(home,away),"goal_timing":goal_timing(xg_h,xg_a),
 "half_time_full_time":half_time_full_time(xg_h,xg_a),
 "goal_difference":goal_difference_distribution(matrix),
 "total_goals":total_goals_distribution(matrix),
 "result_type":result_type_breakdown(matrix),
 "lead_path":lead_path(matrix),
 "first_goal_conversion":first_goal_conversion(matrix),
 "two_goal_lead":two_goal_lead(matrix),
 "late_swing":late_swing(xg_h,xg_a),
 "equalizer_path":equalizer_path(matrix),
 "home_features":h,"away_features":a,
 "explanation":f"Elo {h['elo']} plus home edge vs {a['elo']}. Attack {h['attack']} vs {a['attack']}. Defence weakness {h['defence_weakness']} vs {a['defence_weakness']}."}
def live_fixtures():
 # Fantasy Premier League public API, no key. Falls back to bundled Matchweek 16.
 req=lambda u: json.loads(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"}),timeout=12).read())
 boot=req("https://fantasy.premierleague.com/api/bootstrap-static/")
 nxt=next((e["id"] for e in boot["events"] if e.get("is_next")),16)
 teams={t["id"]:canon(t["name"]) for t in boot["teams"]}
 fx=req(f"https://fantasy.premierleague.com/api/fixtures/?event={nxt}")
 out=[(f["kickoff_time"],teams[f["team_h"]],teams[f["team_a"]]) for f in fx
      if f.get("kickoff_time") and teams.get(f["team_h"]) in TEAMS and teams.get(f["team_a"]) in TEAMS]
 if len(out)<5: raise ValueError("not enough mapped fixtures")
 return out,f"Live Fantasy Premier League API, Matchweek {nxt}, fetched {datetime.datetime.now(datetime.timezone.utc).isoformat()}"
def all_predictions():
 try: fx,source=live_fixtures(); live=True
 except Exception as e: fx,source=FIXTURES,f"Bundled Matchweek 16 snapshot {SNAPSHOT_DATE}, live fetch unavailable: {e}"; live=False
 today=datetime.datetime.now(datetime.timezone.utc).date().isoformat()
 stale=bool(fx) and max(k[:10] for k,h,a in fx)<today
 if stale: source+=" These fixtures are in the past. Snapshot predictions only, not upcoming matches."
 return {"source":source,"snapshot_date":SNAPSHOT_DATE,"live_fixtures":live,"fixtures_in_past":stale,
  "model":"Elo plus attack and defence ratings, home advantage, Poisson goal model with Dixon-Coles low score correction (rho -0.08, hand picked, not fitted), logistic blend. Team stats are the Dec 15, 2026 snapshot even when fixtures are live, so predictions get staler every week. Expected goals here means model predicted goals, not shot based xG.",
  "predictions":[{**predict(h,a),"kickoff_utc":k} for k,h,a in fx]}
@app.route("/api/predictions")
def api_predictions(): return jsonify(all_predictions())
@app.route("/api/refresh")
def api_refresh(): return jsonify(all_predictions())
@app.route("/api/teams")
def api_teams(): return jsonify({"snapshot_date":SNAPSHOT_DATE,"teams":[features(t) for t in TEAMS]})
@app.route("/api/predict")
def api_predict():
 h,a=request.args.get("home","Arsenal"),request.args.get("away","Manchester United")
 if canon(h) not in TEAMS or canon(a) not in TEAMS: return jsonify({"error":"unknown team","teams":list(TEAMS)}),400
 try: return jsonify(predict(h,a))
 except ValueError as exc: return jsonify({"error":str(exc)}),400
@app.route("/")
def home():
 data=all_predictions(); rows=""
 for p in data["predictions"]:
  rows+=f"""<article><div class=meta>{p['kickoff_utc'][:10]} {p['kickoff_utc'][11:16]} UTC, confidence {p['confidence']}</div>
  <h2>{p['home']} <span>vs</span> {p['away']}</h2><div class=score>Predicted score {p['most_likely_score']} ({p['most_likely_score_pct']}%)</div>
  <div class=xg>xG {p['home_xg']:.2f} to {p['away_xg']:.2f}</div>
  <div class=xg>Both teams to score {p['markets']['both_teams_to_score_pct']}%, over 2.5 goals {p['markets']['over_2_5_goals_pct']}%, expected points {p['markets']['home_expected_points']:.2f} to {p['markets']['away_expected_points']:.2f}</div>
  <div class=xg>Draw no bet {p['markets']['draw_no_bet_home_pct']}% to {p['markets']['draw_no_bet_away_pct']}%, scoreline spread {p['markets']['effective_scorelines']} effective scorelines, {p['markets']['spread_label'].lower()}</div>
  <div class=xg>Double chance: home or draw {p['markets']['double_chance_home_or_draw_pct']}%, away or draw {p['markets']['double_chance_away_or_draw_pct']}%, home or away {p['markets']['double_chance_home_or_away_pct']}% (scoreline matrix)</div>
  <div class=xg>Home advantage check: {p['home_advantage']['label']}</div>
  <div class=xg>Goal timing: {p['goal_timing']['label']}</div>
  <div class=xg>Half time to full time: {p['half_time_full_time']['label']}</div>
  <div class=xg>{p['goal_difference']['label']}</div>
  <div class=xg>{p['total_goals']['label']}</div>
  <div class=xg>{p['result_type']['label']}</div>
  <div class=xg>{p['lead_path']['label']}</div>
  <div class=xg>{p['first_goal_conversion']['label']}</div>
  <div class=xg>{p['two_goal_lead']['label']}</div>
  <div class=xg>{p['late_swing']['label']}</div>
  <div class=xg>{p['equalizer_path']['label']}</div>
  <div class=bar><i class=home style='width:{p['home_win_pct']}%'></i><i class=draw style='width:{p['draw_pct']}%'></i><i class=away style='width:{p['away_win_pct']}%'></i></div>
  <div class=labels><b>{p['home']} {p['home_win_pct']}%</b><span>Draw {p['draw_pct']}%</span><b>{p['away']} {p['away_win_pct']}%</b></div>
  <p>{p['explanation']}</p></article>"""
 return f"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Premier League Match Predictor</title>
 <style>body{{font-family:Arial;background:#07111f;color:#eef4ff;margin:0;padding:28px}}main{{max-width:1050px;margin:auto}}article{{background:#101d31;border:1px solid #263b5c;border-radius:16px;padding:20px;margin:16px 0}}h1{{font-size:42px}}h2 span{{color:#8ea6c7;font-size:18px}}.meta,.labels,p{{color:#a9bad2}}.bar{{display:flex;height:18px;overflow:hidden;border-radius:99px;background:#333;margin:14px 0}}.home{{background:#37d67a}}.draw{{background:#f5c518}}.away{{background:#4da3ff}}.labels{{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}}.score{{font-size:22px;font-weight:800;color:#f5c518}}.xg{{font-size:18px;margin-top:5px}}a{{color:#7cc4ff}}</style></head>
 <body><main><h1>Premier League Match Predictor</h1><p>{data['source']}</p><p>Model: {data['model']}. Features are Elo style team strength, goals scored, goals conceded, and home advantage. The same goals data feeds several features, so strong teams get counted more than once. Poisson maths with a Dixon-Coles low score correction turns predicted goals into every scoreline probability. Percentages are rough estimates with no backtest behind them, not betting advice and not guarantees. Injuries, lineups, red cards, and luck are not captured.</p>{rows}<p>API: <a href='/api/predictions'>/api/predictions</a></p></main></body></html>"""
if __name__=="__main__": app.run(host="127.0.0.1",port=5007,debug=False)
