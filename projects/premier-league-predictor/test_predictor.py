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
