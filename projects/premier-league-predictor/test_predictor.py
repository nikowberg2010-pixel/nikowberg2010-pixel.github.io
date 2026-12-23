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
