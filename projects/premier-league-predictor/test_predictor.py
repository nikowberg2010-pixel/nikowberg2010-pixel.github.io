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
