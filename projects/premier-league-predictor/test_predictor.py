import pytest
from app import TEAMS, predict

def test_percentages_add_to_100():
    r=predict('Arsenal','Manchester United')
    assert round(r['home_win_pct']+r['draw_pct']+r['away_win_pct'],1)==100.0

def test_team_cannot_play_itself():
    with pytest.raises(ValueError):
        predict('Arsenal','Arsenal')

def test_snapshot_table_is_internally_consistent():
    assert sum(v[5] for v in TEAMS.values())==sum(v[6] for v in TEAMS.values())
    assert sum(v[2] for v in TEAMS.values())==sum(v[4] for v in TEAMS.values())
    for pos,p,w,d,l,gf,ga,pts in TEAMS.values():
        assert w+d+l==p and 3*w+d==pts

from app import canon, goal_markets

def test_markets_are_consistent():
    r = predict('Arsenal', 'Manchester United')
    m = r['markets']
    assert round(m['over_2_5_goals_pct'] + m['under_2_5_goals_pct'], 1) == 100.0
    assert 0 <= m['both_teams_to_score_pct'] <= 100
    assert 0 <= m['home_expected_points'] <= 3 and 0 <= m['away_expected_points'] <= 3
    # Expected points total is 3 minus the draw probability, so under 3.
    assert m['home_expected_points'] + m['away_expected_points'] < 3.0
    # Strong home side keeps a clean sheet more often than the weak away side.
    assert m['home_clean_sheet_pct'] > m['away_clean_sheet_pct']

def test_goal_markets_certain_scoreline():
    matrix = [[0.0] * 8 for _ in range(8)]
    matrix[2][1] = 1.0
    m = goal_markets(matrix)
    assert m['both_teams_to_score_pct'] == 100.0 and m['over_2_5_goals_pct'] == 100.0
    assert m['home_expected_points'] == 3.0 and m['away_expected_points'] == 0.0
    assert m['home_clean_sheet_pct'] == 0.0 and m['away_clean_sheet_pct'] == 0.0

def test_aliases_ignore_case_and_spacing():
    assert canon('  man city ') == 'Manchester City'
    assert canon('ARSENAL') == 'Arsenal'
    assert predict(' arsenal ', 'MAN UTD')['home'] == 'Arsenal'
    with pytest.raises(ValueError):
        predict('Arsenal', ' arsenal ')


from app import dixon_coles_adjust, poisson

def _independent_matrix(xg_h, xg_a):
    matrix = [[poisson(i, xg_h) * poisson(j, xg_a) for j in range(8)] for i in range(8)]
    total = sum(sum(r) for r in matrix)
    return [[v / total for v in r] for r in matrix]

def test_dixon_coles_shifts_low_scores_to_draws():
    base = _independent_matrix(1.4, 1.1)
    adj = dixon_coles_adjust(base, 1.4, 1.1)
    assert abs(sum(sum(r) for r in adj) - 1.0) < 1e-9
    assert adj[0][0] > base[0][0] and adj[1][1] > base[1][1]
    assert adj[1][0] < base[1][0] and adj[0][1] < base[0][1]
    draw_base = sum(base[i][i] for i in range(8))
    draw_adj = sum(adj[i][i] for i in range(8))
    assert draw_adj > draw_base
    # Scores outside the low block keep their relative shape.
    assert abs(adj[3][2] / adj[2][3] - base[3][2] / base[2][3]) < 1e-9

def test_dixon_coles_rho_zero_is_identity():
    base = _independent_matrix(2.0, 0.8)
    adj = dixon_coles_adjust(base, 2.0, 0.8, rho=0.0)
    for i in range(8):
        for j in range(8):
            assert abs(adj[i][j] - base[i][j]) < 1e-12

def test_win_margin_markets():
    from app import goal_markets
    # Hand built matrix: home wins 2-0 half the time, draws 1-1 half.
    m=[[0.0]*8 for _ in range(8)]; m[2][0]=0.5; m[1][1]=0.5
    markets=goal_markets(m)
    assert markets['home_win_by_2_plus_pct']==50.0
    assert markets['away_win_by_2_plus_pct']==0.0
    assert markets['one_goal_game_pct']==0.0
    r=predict('Arsenal','Manchester United')['markets']
    assert 0<=r['home_win_by_2_plus_pct']<=100
    assert r['one_goal_game_pct']>0


def test_draw_no_bet_and_scoreline_spread():
    from app import VERSION, goal_markets
    assert VERSION == 17
    m = predict('Arsenal', 'Manchester United')['markets']
    # Draw no bet is conditional on no draw, so the sides add to 100
    # and the strong home side is favoured once draws are removed.
    assert round(m['draw_no_bet_home_pct'] + m['draw_no_bet_away_pct'], 1) == 100.0
    assert m['draw_no_bet_home_pct'] > m['draw_no_bet_away_pct']
    assert 0 <= m['draw_no_bet_home_pct'] <= 100
    assert m['scoreline_entropy_bits'] > 0 and m['effective_scorelines'] > 1
    assert 0 < m['top_3_scorelines_pct'] <= 100 and m['spread_label']

def test_spread_certain_and_uniform_matrices():
    from app import goal_markets
    certain = [[0.0] * 8 for _ in range(8)]; certain[2][1] = 1.0
    m = goal_markets(certain)
    assert m['draw_no_bet_home_pct'] == 100.0 and m['draw_no_bet_away_pct'] == 0.0
    assert m['scoreline_entropy_bits'] == 0.0 and m['effective_scorelines'] == 1.0
    assert m['top_3_scorelines_pct'] == 100.0
    uniform = [[1.0 / 64] * 8 for _ in range(8)]
    u = goal_markets(uniform)
    # 64 equally likely scorelines is exactly 6 bits of entropy.
    assert u['scoreline_entropy_bits'] == 6.0 and u['effective_scorelines'] == 64.0
    assert round(u['draw_no_bet_home_pct'] + u['draw_no_bet_away_pct'], 1) == 100.0
    draw_only = [[0.0] * 8 for _ in range(8)]; draw_only[1][1] = 1.0
    d = goal_markets(draw_only)
    assert d['draw_no_bet_home_pct'] is None and d['draw_no_bet_away_pct'] is None


def test_double_chance_markets():
    from app import goal_markets
    # Hand built matrix: home wins 2-0 half the time, draws 1-1 half.
    m=[[0.0]*8 for _ in range(8)]; m[2][0]=0.5; m[1][1]=0.5
    markets=goal_markets(m)
    assert markets['double_chance_home_or_draw_pct']==100.0
    assert markets['double_chance_away_or_draw_pct']==50.0
    assert markets['double_chance_home_or_away_pct']==50.0
    # Certain home win and certain draw pin down the other corners.
    home=[[0.0]*8 for _ in range(8)]; home[2][1]=1.0
    h=goal_markets(home)
    assert (h['double_chance_home_or_draw_pct'],h['double_chance_away_or_draw_pct'],
            h['double_chance_home_or_away_pct'])==(100.0,0.0,100.0)
    draw=[[0.0]*8 for _ in range(8)]; draw[1][1]=1.0
    d=goal_markets(draw)
    assert (d['double_chance_home_or_draw_pct'],d['double_chance_away_or_draw_pct'],
            d['double_chance_home_or_away_pct'])==(100.0,100.0,0.0)
    # Real prediction: all in range, and home or draw beats away or
    # draw for the strong home side. Each double chance covers two
    # results, so the three add to 200 percent, give or take rounding.
    r=predict('Arsenal','Manchester United')['markets']
    vals=[r['double_chance_home_or_draw_pct'],r['double_chance_away_or_draw_pct'],
          r['double_chance_home_or_away_pct']]
    assert all(0<=v<=100 for v in vals)
    assert vals[0]>vals[1]
    assert abs(sum(vals)-200.0)<=0.2


def test_home_advantage_sensitivity_neutral_venue():
    from app import home_advantage_sensitivity
    r = predict('Arsenal', 'Manchester United')
    s = r['home_advantage']
    # Neutral percentages are a full outcome split.
    assert round(s['neutral_home_win_pct'] + s['neutral_draw_pct']
                 + s['neutral_away_win_pct'], 1) == 100.0
    # Removing the home edge must lower the home win chance and the
    # home expected goals, and raise the away expected goals.
    assert s['neutral_home_win_pct'] < r['home_win_pct']
    assert s['neutral_home_xg'] < r['home_xg']
    assert s['neutral_away_xg'] > r['away_xg']
    # The gain readout is exactly that home win gap, in points.
    assert s['home_win_pct_gain_from_home_edge'] == round(
        r['home_win_pct'] - s['neutral_home_win_pct'], 1)
    assert s['home_edge_elo'] == 65 and 'neutral venue' in s['label']
    # Even a weak home side gains something from the home edge, and
    # aliases resolve the same way predict does.
    weak = home_advantage_sensitivity('Crystal Palace', 'Arsenal')
    assert weak['home_win_pct_gain_from_home_edge'] > 0
    assert home_advantage_sensitivity(' man city ', 'ARSENAL') == \
        home_advantage_sensitivity('Manchester City', 'Arsenal')
    with pytest.raises(ValueError):
        home_advantage_sensitivity('Arsenal', ' arsenal ')


def test_goal_timing_first_goal_split():
    import math
    from app import goal_timing
    # Equal rates: first goal splits evenly, and the three first
    # goal outcomes add to 100.
    even = goal_timing(1.0, 1.0)
    assert even['first_goal_home_pct'] == even['first_goal_away_pct']
    assert round(even['first_goal_home_pct'] + even['first_goal_away_pct']
                 + even['no_goal_pct'], 1) == 100.0
    # No goal chance is exp(-total), goalless half is exp(-total/2).
    assert abs(even['no_goal_pct'] - round(math.exp(-2.0) * 100, 1)) <= 0.1
    assert abs(even['goalless_first_half_pct']
               - round(math.exp(-1.0) * 100, 1)) <= 0.1
    assert round(even['goalless_first_half_pct']
                 + even['goal_in_first_half_pct'], 1) == 100.0
    # A stronger home attack scores first more often, and a higher
    # scoring match gets its first goal earlier on average.
    strong = goal_timing(2.4, 0.8)
    assert strong['first_goal_home_pct'] > strong['first_goal_away_pct']
    assert strong['expected_first_goal_minute'] < even['expected_first_goal_minute']
    assert goal_timing(0.4, 0.3)['expected_first_goal_minute'] > \
        even['expected_first_goal_minute']
    # Real prediction carries it, in range, with the label.
    r = predict('Arsenal', 'Manchester United')['goal_timing']
    assert 0 <= r['goalless_first_half_pct'] <= 100
    assert r['first_goal_home_pct'] > r['first_goal_away_pct']
    assert 1 <= r['expected_first_goal_minute'] <= 90
    assert 'constant scoring rate' in r['label']
    # Zero rates stay safe instead of dividing by zero.
    zero = goal_timing(0.0, 0.0)
    assert zero['no_goal_pct'] == 100.0
    assert zero['expected_first_goal_minute'] is None


def test_half_time_full_time_paths():
    from app import half_time_full_time
    # Equal rates: half time leads split evenly, paths mirror.
    even = half_time_full_time(1.0, 1.0)
    assert even['half_time_home_lead_pct'] == even['half_time_away_lead_pct']
    assert round(even['half_time_home_lead_pct'] + even['half_time_draw_pct']
                 + even['half_time_away_lead_pct'], 1) == 100.0
    paths = even['paths_pct']
    assert len(paths) == 9
    assert abs(sum(paths.values()) - 100.0) <= 0.5
    assert paths['home_home'] == paths['away_away']
    assert paths['home_away'] == paths['away_home']
    # Comeback wins are exactly the two trailing to winning paths,
    # and a lead not won adds the two lead to draw paths on top.
    assert abs(even['comeback_win_pct']
               - (paths['home_away'] + paths['away_home'])) <= 0.1
    assert even['half_time_lead_not_won_pct'] > even['comeback_win_pct']
    # Half time rows of the path table rebuild the half time split.
    assert abs(paths['home_home'] + paths['home_draw'] + paths['home_away']
               - even['half_time_home_lead_pct']) <= 0.2
    # Strong home side: usually ahead at half time, most likely 1-0,
    # and home lead to home win is the single biggest path.
    r = predict('Arsenal', 'Manchester United')['half_time_full_time']
    assert r['half_time_home_lead_pct'] > r['half_time_away_lead_pct']
    assert r['most_likely_half_time_score'] == '1-0'
    assert max(r['paths_pct'], key=r['paths_pct'].get) == 'home_home'
    assert 0 < r['comeback_win_pct'] < r['half_time_lead_not_won_pct']
    assert 'equal independent halves' in r['label']
    # Zero rates stay safe: 0-0 at half time and full time for sure.
    zero = half_time_full_time(0.0, 0.0)
    assert zero['half_time_draw_pct'] == 100.0
    assert zero['paths_pct']['draw_draw'] == 100.0
    assert zero['comeback_win_pct'] == 0.0
    with pytest.raises(ValueError):
        half_time_full_time(-1.0, 1.0)
    with pytest.raises(ValueError):
        half_time_full_time(float('nan'), 1.0)


def test_goal_difference_distribution():
    from app import goal_difference_distribution
    # Hand built matrix: 3-0 half the time, 1-1 a quarter, 0-2 a quarter.
    m = [[0.0] * 8 for _ in range(8)]
    m[3][0] = 0.5; m[1][1] = 0.25; m[0][2] = 0.25
    g = goal_difference_distribution(m)
    d = g['distribution_pct']
    assert d == {'home_by_3_plus': 50.0, 'home_by_2': 0.0, 'home_by_1': 0.0,
                 'draw': 25.0, 'away_by_1': 0.0, 'away_by_2': 25.0,
                 'away_by_3_plus': 0.0}
    # Expected margin: 0.5*3 + 0.25*0 + 0.25*(-2) = 1.0.
    assert g['expected_goal_difference'] == 1.0
    assert g['most_likely_margin'] == 3 and g['most_likely_margin_pct'] == 50.0
    assert g['decided_by_one_or_drawn_pct'] == 25.0
    # Certain draw pins the middle bucket and a zero expected margin.
    draw = [[0.0] * 8 for _ in range(8)]; draw[2][2] = 1.0
    gd = goal_difference_distribution(draw)
    assert gd['distribution_pct']['draw'] == 100.0
    assert gd['expected_goal_difference'] == 0.0
    assert gd['most_likely_margin'] == 0
    assert gd['decided_by_one_or_drawn_pct'] == 100.0
    # Real prediction: buckets add to exactly 100, the by 2 plus
    # markets rebuild from the buckets, and the expected margin
    # tracks the expected goals gap (small gap allowed for the
    # matrix stopping at 7 goals a side and the Dixon-Coles shift).
    r = predict('Arsenal', 'Manchester United')
    g = r['goal_difference']; d = g['distribution_pct']
    assert round(sum(d.values()), 1) == 100.0
    assert abs(d['home_by_2'] + d['home_by_3_plus']
               - r['markets']['home_win_by_2_plus_pct']) <= 0.11
    assert abs(d['away_by_2'] + d['away_by_3_plus']
               - r['markets']['away_win_by_2_plus_pct']) <= 0.11
    assert abs(g['expected_goal_difference']
               - (r['home_xg'] - r['away_xg'])) <= 0.15
    assert g['expected_goal_difference'] > 0
    assert d['home_by_3_plus'] > d['away_by_3_plus']
    assert 'expected margin' in g['label']
    # A weak home side flips the sign.
    weak = predict('Crystal Palace', 'Arsenal')['goal_difference']
    assert weak['expected_goal_difference'] < 0
    assert weak['most_likely_margin'] < 0
    with pytest.raises(ValueError):
        goal_difference_distribution([])


def test_total_goals_distribution():
    from app import total_goals_distribution
    # Hand built matrix: 3-0 half the time, 1-1 a quarter, 0-2 a quarter.
    # Totals are 3, 2, and 2, so 2 goals carries half the chance.
    m = [[0.0] * 8 for _ in range(8)]
    m[3][0] = 0.5; m[1][1] = 0.25; m[0][2] = 0.25
    g = total_goals_distribution(m)
    assert g['distribution_pct'] == {'0': 0.0, '1': 0.0, '2': 50.0,
                                     '3': 50.0, '4': 0.0, '5_plus': 0.0}
    # Expected total: 0.5*3 + 0.5*2 = 2.5.
    assert g['expected_total_goals'] == 2.5
    assert g['most_likely_total'] in (2, 3)
    assert g['most_likely_total_pct'] == 50.0
    assert g['low_scoring_0_or_1_pct'] == 0.0
    assert g['high_scoring_4_plus_pct'] == 0.0
    # Certain 0-0 pins the zero bucket.
    zero = [[0.0] * 8 for _ in range(8)]; zero[0][0] = 1.0
    gz = total_goals_distribution(zero)
    assert gz['distribution_pct']['0'] == 100.0
    assert gz['expected_total_goals'] == 0.0
    assert gz['low_scoring_0_or_1_pct'] == 100.0
    # Real prediction: buckets add to exactly 100, the 0 and 1
    # buckets rebuild the low scoring share, over 2.5 rebuilds from
    # the 3, 4, and 5 plus buckets, and the expected total tracks
    # the expected goals sum (small gap allowed for the matrix
    # stopping at 7 goals a side and the Dixon-Coles shift).
    r = predict('Arsenal', 'Manchester United')
    g = r['total_goals']; d = g['distribution_pct']
    assert round(sum(d.values()), 1) == 100.0
    assert abs(d['0'] + d['1'] - g['low_scoring_0_or_1_pct']) <= 0.11
    assert abs(d['3'] + d['4'] + d['5_plus']
               - r['markets']['over_2_5_goals_pct']) <= 0.11
    assert abs(d['4'] + d['5_plus'] - g['high_scoring_4_plus_pct']) <= 0.11
    assert abs(g['expected_total_goals']
               - (r['home_xg'] + r['away_xg'])) <= 0.15
    assert g['most_likely_total'] == 3
    assert 'expected' in g['label'] and 'most likely total' in g['label']
    with pytest.raises(ValueError):
        total_goals_distribution([])


def test_result_type_breakdown():
    from app import result_type_breakdown, VERSION
    assert VERSION == 17
    # Hand built matrix: 2-0 half, 1-1 a quarter, 0-1 a quarter.
    m = [[0.0] * 8 for _ in range(8)]
    m[2][0] = 0.5; m[1][1] = 0.25; m[0][1] = 0.25
    g = result_type_breakdown(m)
    assert g['distribution_pct'] == {
        'home_win_to_nil': 50.0, 'home_win_conceding': 0.0,
        'goalless_draw': 0.0, 'score_draw': 25.0,
        'away_win_conceding': 0.0, 'away_win_to_nil': 25.0}
    assert g['most_likely_result_type'] == 'home_win_to_nil'
    assert g['most_likely_result_type_pct'] == 50.0
    assert g['shutout_win_pct'] == 75.0
    # Certain 0-0 pins the goalless draw bucket.
    zero = [[0.0] * 8 for _ in range(8)]; zero[0][0] = 1.0
    gz = result_type_breakdown(zero)
    assert gz['distribution_pct']['goalless_draw'] == 100.0
    assert gz['shutout_win_pct'] == 0.0
    # Real prediction: buckets add to exactly 100, and they rebuild
    # the clean sheet and both teams to score markets, since a home
    # clean sheet is a home win to nil plus a goalless draw, and
    # both teams scoring is a conceding win either way plus a score
    # draw.
    r = predict('Arsenal', 'Manchester United')
    g = r['result_type']; d = g['distribution_pct']
    assert round(sum(d.values()), 1) == 100.0
    assert abs(d['home_win_to_nil'] + d['goalless_draw']
               - r['markets']['home_clean_sheet_pct']) <= 0.11
    assert abs(d['away_win_to_nil'] + d['goalless_draw']
               - r['markets']['away_clean_sheet_pct']) <= 0.11
    assert abs(d['home_win_conceding'] + d['score_draw']
               + d['away_win_conceding']
               - r['markets']['both_teams_to_score_pct']) <= 0.11
    assert g['most_likely_result_type'] == 'home_win_to_nil'
    assert d['home_win_to_nil'] > d['away_win_to_nil']
    assert 'home win to nil' in g['label']
    # A weak home side flips the shutout win to the away side.
    weak = predict('Crystal Palace', 'Arsenal')['result_type']
    assert weak['most_likely_result_type'] == 'away_win_to_nil'
    with pytest.raises(ValueError):
        result_type_breakdown([])


def test_lead_path():
    from app import lead_path, VERSION
    assert VERSION == 17
    # Certain 2-1: three goal orders, home home away, home away
    # home, away home home. Only the last has the home side
    # trailing, only the first is wire to wire, and the away side
    # trails at the end in all three.
    m = [[0.0] * 8 for _ in range(8)]; m[2][1] = 1.0
    g = lead_path(m)
    assert g['home_ever_trails_pct'] == 33.3
    assert g['away_ever_trails_pct'] == 100.0
    assert g['both_sides_lead_pct'] == 33.3
    assert g['home_win_from_behind_pct'] == 33.3
    assert g['home_wire_to_wire_win_pct'] == 33.3
    assert g['away_win_from_behind_pct'] == 0.0
    # Certain 1-1: each side leads in one of the two orders, but
    # both never lead in the same match, and nobody wins.
    draw = [[0.0] * 8 for _ in range(8)]; draw[1][1] = 1.0
    gd = lead_path(draw)
    assert gd['home_ever_trails_pct'] == 50.0
    assert gd['away_ever_trails_pct'] == 50.0
    assert gd['both_sides_lead_pct'] == 0.0
    assert gd['home_wire_to_wire_win_pct'] == 0.0
    # Certain 0-0 and certain 3-0 pin the ends.
    zero = [[0.0] * 8 for _ in range(8)]; zero[0][0] = 1.0
    assert lead_path(zero)['both_sides_lead_pct'] == 0.0
    rout = [[0.0] * 8 for _ in range(8)]; rout[3][0] = 1.0
    assert lead_path(rout)['home_wire_to_wire_win_pct'] == 100.0
    # Real prediction: a strong home side rarely trails, usually
    # wins wire to wire when it wins, and a win from behind plus a
    # wire to wire win cannot pass the matrix home win share.
    r = predict('Arsenal', 'Manchester United')
    g = r['lead_path']; d = r['result_type']['distribution_pct']
    matrix_home_win = d['home_win_to_nil'] + d['home_win_conceding']
    assert g['home_ever_trails_pct'] < g['away_ever_trails_pct']
    assert g['home_wire_to_wire_win_pct'] > g['home_win_from_behind_pct']
    assert (g['home_wire_to_wire_win_pct']
            + g['home_win_from_behind_pct']) <= matrix_home_win + 0.11
    assert g['both_sides_lead_pct'] <= min(g['home_ever_trails_pct'],
                                           g['away_ever_trails_pct']) + 0.11
    assert 'Lead path' in g['label'] and 'equally likely' in g['label']
    # A weak home side flips who trails and who wins wire to wire.
    weak = predict('Crystal Palace', 'Arsenal')['lead_path']
    assert weak['home_ever_trails_pct'] > weak['away_ever_trails_pct']
    assert weak['away_wire_to_wire_win_pct'] > weak['home_wire_to_wire_win_pct']
    with pytest.raises(ValueError):
        lead_path([])


def test_first_goal_conversion():
    from app import first_goal_conversion, VERSION
    assert VERSION == 17
    # Certain 2-1: home scores first in 2 of the 3 goal orders and
    # always wins from there. Away scores first in 1 of 3 and still
    # loses, so the first scorer wins 66.7 percent of the time.
    m = [[0.0] * 8 for _ in range(8)]; m[2][1] = 1.0
    g = first_goal_conversion(m)
    assert g['home_scores_first_pct'] == 66.7
    assert g['away_scores_first_pct'] == 33.3
    assert g['no_goal_pct'] == 0.0
    assert g['if_home_scores_first'] == {
        'win_pct': 100.0, 'draw_pct': 0.0, 'loss_pct': 0.0,
        'expected_points': 3.0}
    assert g['if_away_scores_first']['win_pct'] == 0.0
    assert g['if_away_scores_first']['loss_pct'] == 100.0
    assert g['if_away_scores_first']['expected_points'] == 0.0
    assert g['first_scorer_wins_pct'] == 66.7
    assert g['first_scorer_fails_to_win_pct'] == 33.3
    # Mixed hand matrix: 1-0 half, 0-1 a quarter, 1-1 a quarter.
    # Home first is 0.5 + half of 0.25 = 62.5, and from there the
    # win share is 0.5/0.625 = 80 with 20 drawn. Away first is
    # 37.5, win 0.25/0.375 = 66.7, draw 33.3. First scorer wins
    # 0.75 of all matches here, and every match has a goal.
    mix = [[0.0] * 8 for _ in range(8)]
    mix[1][0] = 0.5; mix[0][1] = 0.25; mix[1][1] = 0.25
    gm = first_goal_conversion(mix)
    assert gm['home_scores_first_pct'] == 62.5
    assert gm['away_scores_first_pct'] == 37.5
    assert gm['if_home_scores_first']['win_pct'] == 80.0
    assert gm['if_home_scores_first']['draw_pct'] == 20.0
    assert gm['if_home_scores_first']['expected_points'] == 2.6
    assert gm['if_away_scores_first']['win_pct'] == 66.7
    assert gm['if_away_scores_first']['draw_pct'] == 33.3
    assert gm['first_scorer_wins_pct'] == 75.0
    # Certain 1-1: first scorer never wins. Certain 0-0: no first
    # scorer at all, so the conditionals are None, not invented.
    draw = [[0.0] * 8 for _ in range(8)]; draw[1][1] = 1.0
    gd = first_goal_conversion(draw)
    assert gd['first_scorer_wins_pct'] == 0.0
    assert gd['if_home_scores_first']['draw_pct'] == 100.0
    zero = [[0.0] * 8 for _ in range(8)]; zero[0][0] = 1.0
    gz = first_goal_conversion(zero)
    assert gz['no_goal_pct'] == 100.0
    assert gz['first_scorer_wins_pct'] is None
    assert gz['if_home_scores_first']['win_pct'] is None
    # Real prediction: who scores first plus no goal adds to 100,
    # each conditional split adds to 100, the strong home side
    # converts a first goal far better than the away side does, and
    # the matrix first goal shares sit near the goal timing readout
    # (small gap allowed, that one works from expected goals and
    # skips the Dixon-Coles shift).
    r = predict('Arsenal', 'Manchester United')
    g = r['first_goal_conversion']
    assert round(g['home_scores_first_pct']
                 + g['away_scores_first_pct']
                 + g['no_goal_pct'], 1) == 100.0
    for side in ('if_home_scores_first', 'if_away_scores_first'):
        c = g[side]
        assert round(c['win_pct'] + c['draw_pct']
                     + c['loss_pct'], 1) == 100.0
        assert 0 <= c['expected_points'] <= 3
    assert (g['if_home_scores_first']['win_pct']
            > g['if_away_scores_first']['win_pct'])
    assert (g['if_home_scores_first']['expected_points']
            > g['if_away_scores_first']['expected_points'])
    assert abs(g['home_scores_first_pct']
               - r['goal_timing']['first_goal_home_pct']) <= 1.0
    assert round(g['first_scorer_wins_pct']
                 + g['first_scorer_fails_to_win_pct'], 1) == 100.0
    assert 'First goal conversion' in g['label']
    assert 'equally likely' in g['label']
    # A weak home side flips who converts better.
    weak = predict('Crystal Palace', 'Arsenal')['first_goal_conversion']
    assert (weak['if_away_scores_first']['win_pct']
            > weak['if_home_scores_first']['win_pct'])
    with pytest.raises(ValueError):
        first_goal_conversion([])


def test_two_goal_lead():
    from app import two_goal_lead, VERSION
    assert VERSION == 17
    # Certain 2-2: six goal orders, and only HHAA ever puts the
    # home side two clear, only AAHH the away side, so each gets
    # two clear 16.7 percent of the time and from there always
    # draws. The rescue share for each side is the same 16.7.
    draw = [[0.0] * 8 for _ in range(8)]; draw[2][2] = 1.0
    gd = two_goal_lead(draw)
    assert gd['home_leads_by_two_pct'] == 16.7
    assert gd['away_leads_by_two_pct'] == 16.7
    assert gd['if_home_leads_by_two'] == {
        'win_pct': 0.0, 'draw_pct': 100.0, 'loss_pct': 0.0,
        'expected_points': 1.0, 'fails_to_win_pct': 100.0}
    assert gd['home_rescue_from_two_down_pct'] == 16.7
    assert gd['away_rescue_from_two_down_pct'] == 16.7
    # Certain 3-2: ten orders. The away side is two clear only in
    # AAHHH, 10 percent, and still loses. The home side is two
    # clear in half the orders and always wins from there.
    m = [[0.0] * 8 for _ in range(8)]; m[3][2] = 1.0
    g = two_goal_lead(m)
    assert g['home_leads_by_two_pct'] == 50.0
    assert g['away_leads_by_two_pct'] == 10.0
    assert g['if_home_leads_by_two']['win_pct'] == 100.0
    assert g['if_away_leads_by_two']['loss_pct'] == 100.0
    assert g['if_away_leads_by_two']['fails_to_win_pct'] == 100.0
    assert g['home_rescue_from_two_down_pct'] == 10.0
    assert g['away_rescue_from_two_down_pct'] == 0.0
    # Certain 2-0 pins one end, certain 1-0 and 0-0 have no two
    # goal lead at all, so the conditionals are None, not invented.
    rout = [[0.0] * 8 for _ in range(8)]; rout[2][0] = 1.0
    gr = two_goal_lead(rout)
    assert gr['home_leads_by_two_pct'] == 100.0
    assert gr['if_home_leads_by_two']['expected_points'] == 3.0
    assert gr['if_away_leads_by_two']['win_pct'] is None
    for score in ((1, 0), (0, 0)):
        one = [[0.0] * 8 for _ in range(8)]; one[score[0]][score[1]] = 1.0
        go = two_goal_lead(one)
        assert go['home_leads_by_two_pct'] == 0.0
        assert go['if_home_leads_by_two']['win_pct'] is None
        assert 'neither side' in go['label']
    # Real prediction: the strong home side gets two clear far
    # more often and almost never throws it away, while the away
    # side getting two clear is rare and far from safe. Getting
    # two clear is a subset of scoring first, so it cannot pass
    # the first goal shares from v14.
    r = predict('Arsenal', 'Manchester United')
    g = r['two_goal_lead']; f = r['first_goal_conversion']
    assert g['home_leads_by_two_pct'] > g['away_leads_by_two_pct']
    assert g['home_leads_by_two_pct'] <= f['home_scores_first_pct'] + 0.11
    assert g['away_leads_by_two_pct'] <= f['away_scores_first_pct'] + 0.11
    for side in ('if_home_leads_by_two', 'if_away_leads_by_two'):
        c = g[side]
        assert round(c['win_pct'] + c['draw_pct']
                     + c['loss_pct'], 1) == 100.0
        assert round(c['win_pct'] + c['fails_to_win_pct'], 1) == 100.0
        assert 0 <= c['expected_points'] <= 3
    assert (g['if_home_leads_by_two']['win_pct']
            > g['if_away_leads_by_two']['win_pct'])
    # A two goal cushion converts better than a first goal for the
    # same side, since the first goal split includes 1-0 leads
    # that are one goal from level.
    assert (g['if_home_leads_by_two']['win_pct']
            > f['if_home_scores_first']['win_pct'])
    assert 'Two goal lead' in g['label']
    assert 'equally likely' in g['label']
    # A weak home side flips who gets two clear and who converts.
    weak = predict('Crystal Palace', 'Arsenal')['two_goal_lead']
    assert weak['away_leads_by_two_pct'] > weak['home_leads_by_two_pct']
    assert (weak['if_away_leads_by_two']['win_pct']
            > weak['if_home_leads_by_two']['win_pct'])
    with pytest.raises(ValueError):
        two_goal_lead([])


def test_late_swing():
    from app import late_swing, VERSION
    assert VERSION == 17
    # No expected goals: level at 75 for certain, nothing changes,
    # and the hold conditionals are None, not invented.
    zero = late_swing(0, 0)
    assert zero['level_at_75_pct'] == 100.0
    assert zero['result_changes_after_75_pct'] == 0.0
    assert zero['goal_after_75_pct'] == 0.0
    assert zero['home_lead_at_75_holds_pct'] is None
    # Equal sides mirror each other, and the three ways the result
    # can change after 75 partition the total change, with leader
    # fails to win covering equalizer plus overturned.
    sym = late_swing(1.4, 1.4)
    assert abs(sym['home_lead_at_75_pct']
               - sym['away_lead_at_75_pct']) <= 0.2
    assert abs(sym['home_lead_at_75_holds_pct']
               - sym['away_lead_at_75_holds_pct']) <= 0.2
    parts = (sym['late_equalizer_pct']
             + sym['late_winner_from_level_pct']
             + sym['lead_overturned_after_75_pct'])
    assert abs(parts - sym['result_changes_after_75_pct']) <= 0.2
    assert abs(sym['leader_at_75_fails_to_win_pct']
               - sym['late_equalizer_pct']
               - sym['lead_overturned_after_75_pct']) <= 0.2
    # A goal in the last 15 minutes under a constant rate is
    # 1 - exp(-total / 6), here total 2.8 expected goals.
    import math
    assert abs(sym['goal_after_75_pct']
               - (1 - math.exp(-2.8 / 6)) * 100) <= 0.2
    # Real prediction: the strong home side usually leads at 75
    # and almost always holds it, the rare away lead at 75 is far
    # less safe, and a level match at 75 is uncommon. The state
    # at 75 adds to 100.
    r = predict('Arsenal', 'Manchester United')
    g = r['late_swing']
    total75 = (g['home_lead_at_75_pct'] + g['level_at_75_pct']
               + g['away_lead_at_75_pct'])
    assert round(total75, 1) == 100.0
    assert g['home_lead_at_75_pct'] > g['level_at_75_pct'] \
        > g['away_lead_at_75_pct']
    assert (g['home_lead_at_75_holds_pct']
            > g['away_lead_at_75_holds_pct'])
    assert g['result_changes_after_75_pct'] < g['goal_after_75_pct']
    assert 'Late swing' in g['label']
    assert 'constant scoring rate' in g['label']
    # A weak home side flips who leads at 75 and who holds it.
    weak = predict('Crystal Palace', 'Arsenal')['late_swing']
    assert weak['away_lead_at_75_pct'] > weak['home_lead_at_75_pct']
    assert (weak['away_lead_at_75_holds_pct']
            > weak['home_lead_at_75_holds_pct'])
    with pytest.raises(ValueError):
        late_swing(-1, 1)
    with pytest.raises(ValueError):
        late_swing(float('nan'), 1)


def test_equalizer_path():
    from app import equalizer_path, VERSION
    assert VERSION == 17
    # Certain 1-1: whoever scores second equalizes, so exactly
    # one equalizer for certain and it ends a draw.
    m = [[0.0] * 8 for _ in range(8)]; m[1][1] = 1.0
    g = equalizer_path(m)
    assert g['any_equalizer_pct'] == 100.0
    assert g['exactly_one_equalizer_pct'] == 100.0
    assert g['two_or_more_equalizers_pct'] == 0.0
    assert g['expected_equalizers'] == 1.0
    assert g['if_equalizer_draw_pct'] == 100.0
    # Certain 2-2: six orders, four of them level twice (the
    # alternating orders), so two or more is 66.7 percent and
    # the expected count is 1.67.
    m = [[0.0] * 8 for _ in range(8)]; m[2][2] = 1.0
    g = equalizer_path(m)
    assert g['two_or_more_equalizers_pct'] == 66.7
    assert g['exactly_one_equalizer_pct'] == 33.3
    assert g['expected_equalizers'] == 1.67
    # Certain 2-1: two of three orders pass through 1-1, so an
    # equalizer 66.7 percent of the time, and it still ends a
    # home win. Certain 1-0 and 0-0 can never have one, so the
    # conditionals are None, not invented.
    m = [[0.0] * 8 for _ in range(8)]; m[2][1] = 1.0
    g = equalizer_path(m)
    assert g['any_equalizer_pct'] == 66.7
    assert g['expected_equalizers'] == 0.67
    assert g['if_equalizer_home_win_pct'] == 100.0
    for score in ((1, 0), (0, 0), (2, 0)):
        one = [[0.0] * 8 for _ in range(8)]; one[score[0]][score[1]] = 1.0
        go = equalizer_path(one)
        assert go['any_equalizer_pct'] == 0.0
        assert go['if_equalizer_draw_pct'] is None
    # Real prediction: an equalizer is a minority path for the
    # strong home side, exactly one plus two or more rebuilds
    # the any share, and when one happens the home side still
    # usually wins. The conditional split adds to 100.
    r = predict('Arsenal', 'Manchester United')
    g = r['equalizer_path']
    assert g['any_equalizer_pct'] == 25.9
    assert g['two_or_more_equalizers_pct'] == 3.7
    assert round(g['exactly_one_equalizer_pct']
                 + g['two_or_more_equalizers_pct'], 1) == 25.9
    assert g['expected_equalizers'] == 0.3
    cond = (g['if_equalizer_home_win_pct']
            + g['if_equalizer_draw_pct']
            + g['if_equalizer_away_win_pct'])
    assert round(cond, 1) == 100.0
    assert (g['if_equalizer_home_win_pct']
            > g['if_equalizer_away_win_pct'])
    assert 'Equalizer path' in g['label']
    assert 'equally likely' in g['label']
    # A weak home side sees more equalizers and they end in
    # away wins far more often.
    weak = predict('Crystal Palace', 'Arsenal')['equalizer_path']
    assert weak['any_equalizer_pct'] > g['any_equalizer_pct']
    assert (weak['if_equalizer_away_win_pct']
            > weak['if_equalizer_home_win_pct'])
    with pytest.raises(ValueError):
        equalizer_path([])
