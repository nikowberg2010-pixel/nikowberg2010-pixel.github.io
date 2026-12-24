from app import build_result, detect_pass_events

def _frames(owner_sequence):
    frames=[]
    for i,owner in enumerate(owner_sequence):
        players=[{"track":1,"pos":[10,10]},{"track":2,"pos":[30,10]}]
        ball=[10,10] if owner==1 else [30,10] if owner==2 else [20,10]
        frames.append({"t":i*0.5,"players":players,"ball":ball})
    return frames

def test_pass_needs_stable_owner_and_receiver():
    events=detect_pass_events(_frames([1,1,1,None,2,2,2]))
    assert len(events)==1 and events[0]["from"]==1 and events[0]["to"]==2
    assert detect_pass_events(_frames([1,None,2]))==[]

def test_empty_track_and_no_ball_possession_do_not_crash():
    tracks=[{"id":1,"team":0,"points":[],"colours":[]},
            {"id":2,"team":1,"points":[{"t":0,"pos":[50,34]},{"t":1,"pos":[51,34]}],"colours":[]}]
    result=build_result({"fps":30,"frames":30,"duration":1,"width":960,"height":540},
                        tracks,[{"t":0,"players":[],"ball":None}])
    assert [t["possession_est_pct"] for t in result["teams"]]==[50.0,50.0]

from app import library_summary, pass_metrics

def _event(sender, receiver, x0=10, x1=30):
    return {"t_start": 1.0, "t_end": 2.0, "from": sender, "to": receiver,
            "path": [{"t": 1.0, "ball": [x0, 10]}, {"t": 2.0, "ball": [x1, 10]}]}

def test_pass_completion_needs_same_team():
    m = pass_metrics([_event(1, 2), _event(1, 3), _event(1, 9)], {1: 0, 2: 0, 3: 1})
    assert m["attempted"] == 3 and m["completed"] == 1 and m["intercepted"] == 1
    assert m["unknown_outcome"] == 1 and m["completion_pct"] == 50.0
    assert m["events"][0]["length_m"] == 20.0 and m["events"][0]["forward_m"] == 20.0
    assert m["teams"][0]["attempted"] == 3 and m["teams"][1]["received"] == 1
    assert pass_metrics([], {})["completion_pct"] is None

def test_build_result_carries_pass_metrics():
    tracks = [{"id": 1, "team": 0, "points": [{"t": 0, "pos": [10, 10]}], "colours": []},
              {"id": 2, "team": 0, "points": [{"t": 0, "pos": [30, 10]}], "colours": []}]
    result = build_result({"fps": 30, "frames": 30, "duration": 1, "width": 960, "height": 540},
                          tracks, _frames([1, 1, 1, None, 2, 2, 2]))
    assert result["version"] == 57
    # v21 tempo rides along: one timed completed pass in a 1 s clip
    # is 60 clip passes per minute, with no gap to measure yet.
    assert result["pass_tempo"]["completed_timed"] == 1
    assert result["pass_tempo"]["median_gap_s"] is None
    assert result["pass_tempo"]["clip_passes_per_min"] == 60.0
    # v22 box entries ride along: that pass ends at y 10, wide of
    # the penalty box, so it is not a box entry.
    assert result["penalty_box_entries"]["completed_with_positions"] == 1
    assert result["penalty_box_entries"]["entries"] == 0
    assert result["switch_of_play_passes"]["switches"] == 0
    # The one synthetic completed pass travels 20 m, so it lands in
    # the long bucket at 100 percent of the distribution.
    dist = result["pass_length_distribution"]
    assert dist["completed_with_positions"] == 1 and dist["longest_m"] == 20.0
    assert [b["count"] for b in dist["buckets"]] == [0, 0, 1, 0]
    assert result["pass_metrics"]["completed"] == 1
    assert result["pass_metrics"]["completion_pct"] == 100.0
    assert result["progressive_passes"]["progressive"] == 1
    # That same synthetic pass moves 20 m toward high x with no
    # sideways movement, and forward stays unknown because
    # attacking direction was not supplied.
    split = result["pass_direction_split"]
    assert split["toward_high_x"] == 1 and split["toward_high_x_share_pct"] == 100.0
    assert split["sideways"] == 0 and split["forward"] is None
    # That one completed pass is the only connection, track 1 to
    # track 2 at 100 percent, and both tracks tie on involvement
    # so the sender ranks as hub on the sent tiebreak.
    network = result["pass_network"]
    assert network["completed_passes"] == 1
    assert network["distinct_connections"] == 1
    assert network["top_connection"]["from_track"] == 1
    assert network["top_connection"]["share_pct"] == 100.0
    assert network["hub_player"]["track"] == 1

def test_library_summary_trend_needs_two_games():
    def game(created, dist, comp):
        return {"id": str(created), "created": created, "source": "clip",
                "players": [{"distance_m": dist, "top_speed_kmh": 20.0}],
                "teams": [{"possession_est_pct": 55.0}],
                "pass_metrics": {"attempted": 4, "completion_pct": comp}}
    assert library_summary([game(1, 100, 50.0)])["trend_first_to_latest"] is None
    lib = library_summary([game(2, 160, 75.0), game(1, 100, 50.0)])
    assert [g["created"] for g in lib["games"]] == [1, 2]
    assert lib["trend_first_to_latest"]["pass_completion_pct_change"] == 25.0
    assert lib["trend_first_to_latest"]["total_distance_m_change"] == 60.0


from app import possession_sequences

def _seq_event(sender, receiver, t0, outcome="completed", team=0, x0=10, x1=30):
    return {"t_start": t0, "t_end": t0 + 1.0, "from": sender, "to": receiver,
            "outcome": outcome, "from_team": team, "to_team": team,
            "path": [{"t": t0, "ball": [x0, 10]}, {"t": t0 + 1.0, "ball": [x1, 10]}]}

def test_possession_sequences_chain_completed_passes():
    events = [_seq_event(1, 2, 0, x0=10, x1=30), _seq_event(2, 3, 3, x0=30, x1=55),
              _seq_event(3, 4, 6, x0=55, x1=70)]
    out = possession_sequences(events)
    assert out["sequence_count"] == 1 and out["longest_passes"] == 3
    assert out["avg_passes_per_sequence"] == 3.0 and out["single_pass_sequences"] == 0
    seq = out["sequences"][0]
    assert seq["players"] == [1, 2, 3, 4] and seq["net_x_change_m"] == 60.0
    assert seq["duration_s"] == 7.0

def test_possession_sequences_break_on_turnover_gap_and_sender():
    events = [_seq_event(1, 2, 0),
              _seq_event(2, 9, 3, outcome="intercepted"),
              _seq_event(9, 8, 5, team=1),
              _seq_event(8, 7, 40, team=1),
              _seq_event(5, 6, 45, team=1)]
    out = possession_sequences(events)
    # Chain 1: single completed pass, then interception breaks it.
    # Chain 2: 9 to 8, then a 34 s gap breaks it, then 8 to 7 alone,
    # then 5 to 6 is a new sender, not the receiver, so it stands alone.
    assert out["sequence_count"] == 4 and out["longest_passes"] == 1
    assert out["single_pass_sequences"] == 4
    assert possession_sequences([])["avg_passes_per_sequence"] is None
    assert possession_sequences([_seq_event(1, 2, 0, outcome="unknown")])["sequence_count"] == 0

def test_pass_thirds_counts_completed_only():
    from app import pass_thirds
    def ev(x0,x1,outcome="completed"):
        return {"outcome":outcome,"path":[{"ball":[x0,34]},{"ball":[x1,34]}]}
    out=pass_thirds([ev(10,30),ev(40,75),ev(80,90),ev(10,80,outcome="intercepted")])
    assert out["starts_by_third"]==[1,1,1]
    assert out["reached_high_x_third"]==2
    assert out["completed_with_positions"]==3
    assert pass_thirds([])["starts_pct_by_third"]==[None,None,None]


def test_progressive_passes_absolute_gain_when_direction_unknown():
    from app import progressive_passes
    def ev(x0, x1, team=0, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [x0, 34]}, {"ball": [x1, 34]}]}
    out = progressive_passes([ev(10, 30), ev(50, 40), ev(60, 40, team=1),
                              ev(10, 40, outcome="intercepted")])
    # 20 m gain and 20 m the other way count, 10 m does not, and the
    # interception never counts. Direction unknown is stated plainly.
    assert out["completed_with_positions"] == 3 and out["progressive"] == 2
    assert out["progressive_share_pct"] == 66.7 and out["avg_x_gain_m"] == 20.0
    assert out["direction_known"] is False
    assert out["teams"][0]["progressive"] == 1 and out["teams"][1]["progressive"] == 1
    assert progressive_passes([])["progressive_share_pct"] is None

def test_progressive_passes_respect_attacking_direction_when_known():
    from app import progressive_passes
    def ev(x0, x1, team):
        return {"outcome": "completed", "from_team": team,
                "path": [{"ball": [x0, 34]}, {"ball": [x1, 34]}]}
    # Team 0 attacks high x, team 1 attacks low x. A long pass back
    # toward a team own end is not progressive in this mode.
    out = progressive_passes([ev(10, 30, 0), ev(30, 10, 0),
                              ev(90, 70, 1), ev(70, 90, 1)],
                             attacking_sign_by_team={0: 1, 1: -1})
    assert out["direction_known"] is True and out["progressive"] == 2
    assert out["teams"][0]["progressive_share_pct"] == 50.0
    assert out["teams"][1]["progressive_share_pct"] == 50.0


def test_switch_of_play_passes_count_lateral_shift_both_ways():
    from app import switch_of_play_passes
    def ev(y0, y1, team=0, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [50, y0]}, {"ball": [52, y1]}]}
    out = switch_of_play_passes([ev(5, 45), ev(60, 35, team=1), ev(30, 42),
                                 ev(5, 60, outcome="intercepted")])
    # 40 m and 25 m lateral shifts count, 12 m does not, and the
    # interception never counts even though it travels furthest.
    assert out["completed_with_positions"] == 3 and out["switches"] == 2
    assert out["switch_share_pct"] == 66.7 and out["avg_lateral_shift_m"] == 32.5
    assert out["switches_to_high_y"] == 1 and out["switches_to_low_y"] == 1
    assert out["teams"][0]["switches"] == 1 and out["teams"][0]["switch_share_pct"] == 50.0
    assert out["teams"][1]["avg_lateral_shift_m"] == 25.0
    assert "clip orientation" in out["note"]
    assert switch_of_play_passes([])["switch_share_pct"] is None
    assert switch_of_play_passes([])["avg_lateral_shift_m"] is None

def test_switch_of_play_threshold_is_inclusive_and_configurable():
    from app import switch_of_play_passes
    def ev(y0, y1):
        return {"outcome": "completed", "from_team": 0,
                "path": [{"ball": [50, y0]}, {"ball": [50, y1]}]}
    # Exactly 20 m counts at the default threshold, 19.9 m does not,
    # and a lower threshold lets the shorter switch in.
    assert switch_of_play_passes([ev(10, 30), ev(10, 29.9)])["switches"] == 1
    assert switch_of_play_passes([ev(10, 29.9)], min_lateral_shift_m=15.0)["switches"] == 1
    # A completed pass with no ball path is skipped, not crashed on.
    assert switch_of_play_passes([{"outcome": "completed", "from_team": 0, "path": []}])["completed_with_positions"] == 0

def test_pass_length_distribution_buckets_completed_only():
    from app import pass_length_distribution
    def ev(length, team=0, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [10, 34]}, {"ball": [10 + length, 34]}]}
    out = pass_length_distribution([
        ev(5), ev(9.9, team=1), ev(10), ev(19.9), ev(20, team=1),
        ev(34.9), ev(35), ev(60, team=1),
        ev(50, outcome="intercepted"), ev(3, outcome="unknown")])
    # Boundaries belong to the higher bucket. The intercepted 50 m
    # ball and the unknown outcome never count.
    assert out["completed_with_positions"] == 8
    assert [b["label"] for b in out["buckets"]] == ["short", "medium", "long", "very_long"]
    assert [b["count"] for b in out["buckets"]] == [2, 2, 2, 2]
    assert [b["share_pct"] for b in out["buckets"]] == [25.0, 25.0, 25.0, 25.0]
    assert out["buckets"][0]["teams"] == [1, 1]
    assert out["buckets"][3]["teams"] == [1, 1]
    assert out["buckets"][3]["max_m"] is None
    assert out["longest_m"] == 60.0
    assert "straight line" in out["note"]

def test_pass_length_distribution_empty_and_missing_path():
    from app import pass_length_distribution
    out = pass_length_distribution([])
    assert out["completed_with_positions"] == 0 and out["longest_m"] is None
    assert [b["share_pct"] for b in out["buckets"]] == [None, None, None, None]
    # A completed pass with no ball path is skipped, not crashed on,
    # and a diagonal pass measures the straight line distance.
    diag = {"outcome": "completed", "from_team": 0,
            "path": [{"ball": [0, 0]}, {"ball": [3, 4]}]}
    out = pass_length_distribution([diag, {"outcome": "completed", "path": []}])
    assert out["completed_with_positions"] == 1 and out["longest_m"] == 5.0
    assert out["buckets"][0]["count"] == 1

def test_pass_direction_split_classes_by_dominant_movement():
    from app import pass_direction_split
    def ev(x0, y0, x1, y1, team=0, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [x0, y0]}, {"ball": [x1, y1]}]}
    out = pass_direction_split([
        ev(10, 34, 30, 36), ev(30, 34, 12, 30),
        ev(50, 10, 53, 40, team=1), ev(50, 58, 40, 48, team=1),
        ev(10, 10, 90, 10, outcome="intercepted"),
        ev(10, 10, 10, 60, outcome="unknown")])
    # 20 m along x beats 2 m across, 18 m back beats 4 m across,
    # 30 m across beats 3 m along x, and equal 10 m movements count
    # as along x, not sideways. The interception and the unknown
    # outcome never count. Attacking direction is not supplied, so
    # forward and backward stay unknown instead of being guessed.
    assert out["completed_with_positions"] == 4
    assert out["toward_high_x"] == 1 and out["toward_low_x"] == 2
    assert out["sideways"] == 1 and out["sideways_share_pct"] == 25.0
    assert out["direction_known"] is False
    assert out["forward"] is None and out["backward"] is None
    assert out["forward_share_pct"] is None
    assert "unknown instead of being guessed" in out["note"]
    assert out["teams"][0]["toward_high_x_share_pct"] == 50.0
    assert out["teams"][1]["sideways"] == 1
    assert out["teams"][1]["toward_low_x_share_pct"] == 50.0

def test_pass_direction_split_forward_only_when_direction_known():
    from app import pass_direction_split
    def ev(x0, x1, team):
        return {"outcome": "completed", "from_team": team,
                "path": [{"ball": [x0, 34]}, {"ball": [x1, 34]}]}
    # Team 0 attacks high x, team 1 attacks low x, so a pass toward
    # low x is forward for team 1 and backward for team 0.
    out = pass_direction_split(
        [ev(10, 30, 0), ev(30, 10, 0), ev(90, 70, 1), ev(70, 90, 1)],
        attacking_sign_by_team={0: 1, 1: -1})
    assert out["direction_known"] is True
    assert out["forward"] == 2 and out["backward"] == 2
    assert out["forward_share_pct"] == 50.0
    assert out["teams"][0]["forward"] == 1 and out["teams"][0]["backward"] == 1
    assert out["teams"][1]["forward"] == 1 and out["teams"][1]["backward"] == 1
    assert out["teams"][1]["toward_low_x"] == 1

def test_pass_direction_split_empty_unknown_team_and_no_movement():
    from app import pass_direction_split
    out = pass_direction_split([])
    assert out["completed_with_positions"] == 0
    assert out["toward_high_x_share_pct"] is None
    assert out["sideways_share_pct"] is None and out["forward"] is None
    # A completed pass with an unknown team counts overall but for
    # neither team, a pass with no net movement is counted on its
    # own instead of being forced into a direction, and a completed
    # pass with no ball path is skipped, not crashed on.
    out = pass_direction_split([
        {"outcome": "completed", "from_team": None,
         "path": [{"ball": [10, 34]}, {"ball": [30, 34]}]},
        {"outcome": "completed", "from_team": 0,
         "path": [{"ball": [50, 34]}, {"ball": [50, 34]}]},
        {"outcome": "completed", "from_team": 0, "path": []}])
    assert out["completed_with_positions"] == 2
    assert out["toward_high_x"] == 1 and out["no_net_movement"] == 1
    assert out["teams"][0]["completed"] == 1
    assert out["teams"][0]["no_net_movement"] == 1
    assert out["teams"][1]["completed"] == 0

def test_pass_network_top_connection_and_hub():
    from app import pass_network
    def ev(sender, receiver, team=0, outcome="completed"):
        return {"from": sender, "to": receiver, "outcome": outcome,
                "from_team": team, "to_team": team}
    out = pass_network([
        ev(4, 8), ev(8, 4), ev(4, 8), ev(4, 8), ev(8, 10),
        ev(9, 7, team=1), ev(7, 9, team=1),
        ev(4, 9, outcome="intercepted"), ev(4, 8, outcome="unknown"),
        ev(4, 4), ev(None, 8)])
    # 7 completed passes over 5 ordered connections. 4 to 8 repeats
    # 3 times, 8 to 4 is a different connection, and the interception,
    # unknown outcome, self pass, and missing sender never count.
    assert out["completed_passes"] == 7
    assert out["distinct_connections"] == 5
    assert out["repeat_connections"] == 1
    assert out["repeat_connection_passes"] == 3
    assert out["top_connection"]["from_track"] == 4
    assert out["top_connection"]["to_track"] == 8
    assert out["top_connection"]["passes"] == 3
    assert out["top_connection"]["share_pct"] == 42.9
    # Track 4 sent 3 and received 1, track 8 sent 2 and received 3,
    # so 8 is the hub with 5 involvements, 35.7 percent of 14.
    assert out["hub_player"]["track"] == 8
    assert out["hub_player"]["sent"] == 2 and out["hub_player"]["received"] == 3
    assert out["hub_player"]["total"] == 5
    assert out["hub_player"]["distinct_partners"] == 2
    assert out["hub_player"]["involvement_share_pct"] == 35.7
    assert out["players_involved"] == 5
    assert out["teams"][0]["completed"] == 5
    assert out["teams"][0]["distinct_connections"] == 3
    assert out["teams"][0]["top_connection_share_pct"] == 60.0
    assert out["teams"][1]["completed"] == 2
    assert out["teams"][1]["repeat_connections"] == 0
    assert "per clip" in out["note"]

def test_pass_network_empty_and_top_n():
    from app import pass_network
    out = pass_network([])
    assert out["completed_passes"] == 0 and out["distinct_connections"] == 0
    assert out["top_connection"] is None and out["hub_player"] is None
    assert out["teams"][0]["top_connection_share_pct"] is None
    def ev(sender, receiver):
        return {"from": sender, "to": receiver, "outcome": "completed",
                "from_team": 0, "to_team": 0}
    out = pass_network([ev(1, 2), ev(2, 3), ev(3, 1)], top_n=2)
    assert len(out["top_connections"]) == 2 and len(out["connections"]) == 3
    # Equal counts rank in track order, so the output is stable.
    assert [(c["from_track"], c["to_track"]) for c in out["connections"]] == [(1, 2), (2, 3), (3, 1)]

def test_pass_tempo_median_beats_stoppage_skew():
    from app import pass_tempo
    def ev(t, team=0, outcome="completed"):
        return {"outcome": outcome, "from_team": team, "t_start": t}
    # Team 0 passes every 2 s, then a 30 s stoppage. Team 1 passes
    # every 10 s. The interception and the untimed completed pass
    # never count.
    out = pass_tempo([ev(0), ev(2), ev(4), ev(6), ev(36),
                      ev(1, 1), ev(11, 1), ev(21, 1),
                      ev(3, 0, "intercepted"),
                      {"outcome": "completed", "from_team": 0,
                       "t_start": None}],
                     clip_duration_s=60)
    assert out["completed_timed"] == 8
    team0, team1 = out["teams"]
    # Median gap shows the real 2 s rhythm, 30 passes per minute at
    # that spacing, while the mean is dragged to 9 s by the stoppage
    # and clip tempo, stoppage included, is only 5 per minute.
    assert team0["median_gap_s"] == 2.0
    assert team0["median_tempo_passes_per_min"] == 30.0
    assert team0["mean_gap_s"] == 9.0 and team0["longest_gap_s"] == 30.0
    assert team0["clip_passes_per_min"] == 5.0
    assert team1["median_gap_s"] == 10.0
    assert team1["median_tempo_passes_per_min"] == 6.0
    assert "clip tempo" in out["note"]

def test_pass_tempo_empty_single_and_no_duration():
    from app import pass_tempo, VERSION
    assert VERSION == 57
    out = pass_tempo([])
    assert out["completed_timed"] == 0
    assert out["median_gap_s"] is None
    assert out["median_tempo_passes_per_min"] is None
    assert out["clip_passes_per_min"] is None
    assert out["teams"][0]["median_gap_s"] is None
    # One timed pass has no gap to measure, and without a clip
    # duration there is no clip tempo, both reported as None.
    out = pass_tempo([{"outcome": "completed", "from_team": 1,
                       "t_start": 5.0}])
    assert out["completed_timed"] == 1 and out["median_gap_s"] is None
    assert out["clip_passes_per_min"] is None
    assert out["teams"][1]["first_pass_s"] == 5.0
    # Out of order input is sorted before gaps are measured, and a
    # completed pass with an unknown team counts overall only.
    out = pass_tempo([{"outcome": "completed", "from_team": None,
                       "t_start": 9.0},
                      {"outcome": "completed", "from_team": 0,
                       "t_start": 3.0},
                      {"outcome": "completed", "from_team": 0,
                       "t_start": 6.0}], clip_duration_s=30)
    assert out["median_gap_s"] == 3.0
    assert out["teams"][0]["completed_timed"] == 2
    assert out["teams"][1]["completed_timed"] == 0
    assert out["clip_passes_per_min"] == 6.0


def test_penalty_box_entries_count_completed_only():
    from app import penalty_box_entries
    def ev(team, start, end, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": start}, {"ball": end}]}
    out = penalty_box_entries([
        ev(0, [75, 34], [95, 34]),    # high x box entry
        ev(0, [80, 10], [92, 20]),    # high x box entry from wide
        ev(0, [95, 34], [100, 30]),   # inside to inside, not an entry
        ev(0, [50, 34], [60, 34]),    # midfield pass
        ev(1, [30, 34], [10, 34]),    # low x box entry
        ev(1, [75, 5], [95, 5]),      # ends wide of the box, no entry
        ev(1, [75, 34], [95, 34], "intercepted"),  # never counts
        ev(0, [88.5, 13.84], [88.5, 13.84]),  # on the line, inside
    ])
    assert out["completed_with_positions"] == 7
    assert out["entries"] == 3
    assert out["low_x_entries"] == 1 and out["high_x_entries"] == 2
    assert out["ended_in_box"] == 5
    assert out["entry_share_pct"] == 42.9
    team0, team1 = out["teams"]
    assert team0["entries"] == 2 and team0["entry_share_pct"] == 40.0
    assert team1["entries"] == 1 and team1["low_x_entries"] == 1
    # Attacking direction unknown, so attacking entries stay None
    # and the note says entries are by pitch end.
    assert out["attacking_box_entries"] is None
    assert team0["attacking_box_entries"] is None
    assert "by pitch end" in out["note"]
    assert "Dribbles" in out["note"]


def test_penalty_box_entries_attacking_direction_and_edges():
    from app import penalty_box_entries, VERSION
    assert VERSION == 57
    def ev(team, start, end, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": start}, {"ball": end}]}
    events = [ev(0, [75, 34], [95, 34]), ev(0, [30, 34], [10, 34]),
              ev(1, [30, 34], [10, 34]), ev(1, [75, 34], [95, 34])]
    # Team 0 attacks high x, team 1 attacks low x, so each has one
    # attacking entry and one entry into its own end box.
    out = penalty_box_entries(events, attacking_sign_by_team={0: 1, 1: -1})
    assert out["direction_known"] is True
    assert out["entries"] == 4 and out["attacking_box_entries"] == 2
    assert [t["attacking_box_entries"] for t in out["teams"]] == [1, 1]
    # Empty, missing path, malformed and unknown team passes never
    # crash and never invent an entry.
    empty = penalty_box_entries([])
    assert empty["entries"] == 0 and empty["entry_share_pct"] is None
    assert empty["teams"][0]["completed"] == 0
    messy = penalty_box_entries([
        {"outcome": "completed", "from_team": 0, "path": []},
        {"outcome": "completed", "from_team": 0,
         "path": [{"ball": [75, 34]}]},
        {"outcome": "completed", "from_team": None,
         "path": [{"ball": [75, 34]}, {"ball": [95, 34]}]},
        {"outcome": "completed", "from_team": 0,
         "path": [{"ball": [75, 34]}, {"ball": [float("nan"), 34]}]},
        {"outcome": "unknown", "from_team": 0,
         "path": [{"ball": [75, 34]}, {"ball": [95, 34]}]},
    ])
    # Only the unknown team pass has usable positions, and it
    # counts overall but for neither team.
    assert messy["completed_with_positions"] == 1
    assert messy["entries"] == 1 and messy["high_x_entries"] == 1
    assert [t["completed"] for t in messy["teams"]] == [0, 0]


def test_pass_completion_by_length_synthetic():
    from app import pass_completion_by_length, VERSION
    assert VERSION == 57
    def ev(team, length, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [0, 34]}, {"ball": [length, 34]}]}
    events = []
    events += [ev(0, 5)] * 5 + [ev(0, 6, "intercepted")]
    events += [ev(0, 15)] * 3 + [ev(0, 15, "intercepted")]
    events += [ev(0, 25)] * 2 + [ev(0, 28, "intercepted")] * 2
    events += [ev(0, 40), ev(0, 45, "intercepted")]
    events += [ev(1, 5)] * 2 + [ev(1, 15, "intercepted"), ev(1, 25)]
    events += [ev(0, 5, "unknown"), ev(1, 40, "unknown")]
    out = pass_completion_by_length(events)
    # Unknown outcomes are excluded, never guessed, so attempted
    # is 20 known outcome passes, not 22 transfers.
    assert out["attempted"] == 20 and out["unknown_excluded"] == 2
    assert out["completed"] == 14 and out["intercepted"] == 6
    assert out["completion_pct"] == 70.0
    buckets = {b["bucket"]: b for b in out["buckets"]}
    assert buckets["short"]["completion_pct"] == 87.5
    assert buckets["medium"]["completion_pct"] == 60.0
    assert buckets["long"]["completion_pct"] == 60.0
    assert buckets["very_long"]["completion_pct"] == 50.0
    # Two very long attempts is a small sample and says so.
    assert buckets["very_long"]["small_sample"] is True
    assert buckets["short"]["small_sample"] is False
    assert out["long_plus_attempted"] == 7
    assert out["long_plus_completion_pct"] == 57.1
    assert out["drop_off_pct_points"] == 30.4
    team0, team1 = out["teams"]
    # Team 0 looks tidy short, 83.3 percent, but only half its
    # long passes arrive, a 33.3 point drop off overall stats hide.
    assert team0["completion_pct"] == 68.8
    assert team0["short_completion_pct"] == 83.3
    assert team0["long_plus_completion_pct"] == 50.0
    assert team0["drop_off_pct_points"] == 33.3
    assert team1["attempted"] == 4 and team1["completion_pct"] == 75.0
    assert "small sample" in out["note"]


def test_pass_completion_by_length_edges():
    from app import pass_completion_by_length, demo_result
    empty = pass_completion_by_length([])
    assert empty["attempted"] == 0 and empty["completion_pct"] is None
    assert empty["drop_off_pct_points"] is None
    assert all(b["completion_pct"] is None for b in empty["buckets"])
    # Bucket edges match v18: exactly 10 m is medium, 20 m is
    # long, 35 m is very long. Malformed and positionless passes
    # are skipped, unknown team counts overall only.
    def ev(team, length, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [0, 34]}, {"ball": [length, 34]}]}
    out = pass_completion_by_length([
        ev(0, 10), ev(0, 20), ev(0, 35), ev(None, 5),
        {"outcome": "completed", "from_team": 0, "path": []},
        {"outcome": "intercepted", "from_team": 0,
         "path": [{"ball": [0, 34]}, {"ball": [float("nan"), 34]}]},
    ])
    buckets = {b["bucket"]: b for b in out["buckets"]}
    assert out["attempted"] == 4
    assert buckets["short"]["attempted"] == 1
    assert buckets["medium"]["attempted"] == 1
    assert buckets["long"]["attempted"] == 1
    assert buckets["very_long"]["attempted"] == 1
    assert out["teams"][0]["attempted"] == 3
    # The demo result carries the new stat end to end.
    demo = demo_result()
    assert demo["version"] == 57
    assert "pass_completion_by_length" in demo
    assert demo["pass_completion_by_length"]["attempted"] >= 0


def test_pass_completion_by_direction_synthetic():
    from app import pass_completion_by_direction, VERSION
    assert VERSION == 57
    def ev(team, dx, dy, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [50, 34]},
                         {"ball": [50 + dx, 34 + dy]}]}
    # Team 0 attacks toward high x, team 1 toward low x.
    events = []
    events += [ev(0, 10, 2)] * 6 + [ev(0, 10, 2, "intercepted")] * 2
    events += [ev(0, 2, 10)] * 4 + [ev(0, 2, 10, "intercepted")]
    events += [ev(0, -8, 1)] * 3
    events += [ev(1, -10, 2)] * 2 + [ev(1, -10, 2, "intercepted")] * 2
    events += [ev(1, 2, 10), ev(1, 2, 10, "intercepted")]
    events += [ev(1, 8, 1)] * 2
    events += [ev(0, 10, 2, "unknown"), ev(1, 2, 10, "unknown"),
               ev(0, 0, 0)]
    out = pass_completion_by_direction(
        events, attacking_sign_by_team={0: 1, 1: -1})
    # Unknown outcomes are excluded and the no net movement pass
    # is counted separately, so attempted is 24, not 27 transfers.
    assert out["attempted"] == 24 and out["unknown_excluded"] == 2
    assert out["no_net_movement"] == 1
    assert out["completed"] == 18 and out["intercepted"] == 6
    assert out["completion_pct"] == 75.0
    # Forward is half of all attempts but completes at only
    # 66.7 percent, lateral 71.4, backward a perfect 100 on a
    # small sample, a minus 33.3 point forward gap the overall
    # 75.0 percent hides.
    assert out["forward_attempted"] == 12
    assert out["forward_share_pct"] == 50.0
    assert out["forward_completion_pct"] == 66.7
    assert out["lateral_attempted"] == 7
    assert out["lateral_share_pct"] == 29.2
    assert out["lateral_completion_pct"] == 71.4
    assert out["backward_attempted"] == 5
    assert out["backward_share_pct"] == 20.8
    assert out["backward_completion_pct"] == 100.0
    assert out["forward_minus_backward_completion_pct_points"] == -33.3
    # The raw pitch directions behind those numbers.
    assert out["toward_high_x_attempted"] == 10
    assert out["toward_high_x_completion_pct"] == 80.0
    assert out["toward_low_x_attempted"] == 7
    assert out["toward_low_x_completion_pct"] == 71.4
    team0, team1 = out["teams"]
    assert team0["attempted"] == 16 and team0["completion_pct"] == 81.2
    assert team0["forward_completion_pct"] == 75.0
    assert team0["lateral_completion_pct"] == 80.0
    assert team0["backward_completion_pct"] == 100.0
    assert team1["attempted"] == 8 and team1["completion_pct"] == 62.5
    assert team1["forward_attempted"] == 4
    assert team1["forward_completion_pct"] == 50.0
    assert team1["lateral_completion_pct"] == 50.0
    # Backward buckets are small samples and say so.
    dirs = {d["direction"]: d for d in out["directions"]}
    assert dirs["lateral"]["small_sample"] is False
    assert team1["directions"][0]["small_sample"] is True
    assert "small sample" in out["note"]


def test_pass_completion_by_direction_edges():
    from app import pass_completion_by_direction, demo_result
    def ev(team, dx, dy, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [50, 34]},
                         {"ball": [50 + dx, 34 + dy]}]}
    events = [ev(0, 10, 2), ev(1, -10, 2, "intercepted"),
              ev(None, 2, 10)]
    # Without attacking signs, forward and backward stay unknown
    # instead of guessed, lateral still reports, and the unknown
    # team pass counts overall but for neither team.
    out = pass_completion_by_direction(events)
    assert out["direction_known"] is False
    assert out["forward_attempted"] is None
    assert out["forward_completion_pct"] is None
    assert out["backward_completion_pct"] is None
    assert out["forward_minus_backward_completion_pct_points"] is None
    assert out["lateral_attempted"] == 1
    assert out["lateral_completion_pct"] == 100.0
    assert out["attempted"] == 3
    assert [t["attempted"] for t in out["teams"]] == [1, 1]
    assert "stay unknown" in out["note"]
    # With signs, the unknown team pass is kept out of forward
    # and backward shares, which use known team attempts.
    signed = pass_completion_by_direction(
        events, attacking_sign_by_team={0: 1, 1: -1})
    assert signed["forward_attempted"] == 2
    assert signed["forward_share_pct"] == 100.0
    assert signed["forward_completion_pct"] == 50.0
    # Diagonal passes, x movement equal to y movement, count as
    # toward high or low x, matching the v19 rule. Malformed and
    # positionless passes are skipped.
    diag = pass_completion_by_direction([
        ev(0, 5, 5), ev(0, -5, 5),
        {"outcome": "completed", "from_team": 0, "path": []},
        {"outcome": "intercepted", "from_team": 0,
         "path": [{"ball": [50, 34]},
                  {"ball": [float("nan"), 34]}]},
    ])
    assert diag["attempted"] == 2
    assert diag["toward_high_x_attempted"] == 1
    assert diag["toward_low_x_attempted"] == 1
    assert diag["lateral_attempted"] == 0
    empty = pass_completion_by_direction([])
    assert empty["attempted"] == 0 and empty["completion_pct"] is None
    assert all(d["completion_pct"] is None for d in empty["directions"])
    # The demo result carries the new stat end to end.
    demo = demo_result()
    assert demo["version"] == 57
    assert "pass_completion_by_direction" in demo
    assert demo["pass_completion_by_direction"]["attempted"] >= 0


def test_pass_completion_by_third_synthetic():
    from app import pass_completion_by_third, VERSION
    assert VERSION == 57
    def ev(team, start_x, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [start_x, 34]},
                         {"ball": [start_x + 5, 34]}]}
    events = []
    # Team 0: tidy starting low, wasteful starting high.
    events += [ev(0, 20)] * 8 + [ev(0, 20, "intercepted")] * 2
    events += [ev(0, 50)] * 6 + [ev(0, 50, "intercepted")] * 2
    events += [ev(0, 80)] * 2 + [ev(0, 80, "intercepted")] * 3
    # Team 1: the mirror image, better starting high.
    events += [ev(1, 20), ev(1, 20, "intercepted")]
    events += [ev(1, 50)] * 4 + [ev(1, 50, "intercepted")]
    events += [ev(1, 80)] * 6 + [ev(1, 80, "intercepted")] * 2
    events += [ev(0, 20, "unknown"), ev(1, 80, "unknown")]
    out = pass_completion_by_third(events)
    # Unknown outcomes are excluded, never guessed, so attempted
    # is 38 known outcome passes, not 40 transfers.
    assert out["attempted"] == 38 and out["unknown_excluded"] == 2
    assert out["completed"] == 27 and out["intercepted"] == 11
    assert out["completion_pct"] == 71.1
    assert out["low_x_attempted"] == 12
    assert out["low_x_share_pct"] == 31.6
    assert out["low_x_completion_pct"] == 75.0
    assert out["middle_attempted"] == 13
    assert out["middle_completion_pct"] == 76.9
    assert out["high_x_attempted"] == 13
    assert out["high_x_completion_pct"] == 61.5
    assert out["high_minus_low_completion_pct_points"] == -13.5
    team0, team1 = out["teams"]
    # Team 0 completes 80.0 percent starting in the low x third
    # but only 40.0 starting high, a minus 40.0 point gap the
    # overall 69.6 percent hides. Team 1 runs the other way.
    assert team0["attempted"] == 23 and team0["completion_pct"] == 69.6
    assert team0["low_x_completion_pct"] == 80.0
    assert team0["middle_completion_pct"] == 75.0
    assert team0["high_x_completion_pct"] == 40.0
    assert team0["high_minus_low_completion_pct_points"] == -40.0
    assert team1["attempted"] == 15 and team1["completion_pct"] == 73.3
    assert team1["low_x_completion_pct"] == 50.0
    assert team1["high_x_completion_pct"] == 75.0
    assert team1["high_minus_low_completion_pct_points"] == 25.0
    # Team 1 low x is two attempts, a small sample, and says so.
    thirds1 = {t["third"]: t for t in team1["thirds"]}
    assert thirds1["low_x"]["small_sample"] is True
    assert thirds1["high_x"]["small_sample"] is False
    # Bands are pitch x only, never defensive or final.
    assert "defensive or" in out["note"] and "small sample" in out["note"]


def test_pass_completion_by_third_edges():
    from app import pass_completion_by_third, demo_result
    def ev(team, start_x, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [start_x, 34]},
                         {"ball": [start_x + 5, 34]}]}
    # Band edges match v15: exactly 35 m starts in the middle
    # third, exactly 70 m in the high x third. Unknown team
    # counts overall only, malformed passes are skipped.
    out = pass_completion_by_third([
        ev(0, 34.9), ev(0, 35), ev(0, 70), ev(None, 10),
        {"outcome": "completed", "from_team": 0, "path": []},
        {"outcome": "intercepted", "from_team": 0,
         "path": [{"ball": [float("nan"), 34]}, {"ball": [40, 34]}]},
    ])
    thirds = {t["third"]: t for t in out["thirds"]}
    assert out["attempted"] == 4
    assert thirds["low_x"]["attempted"] == 2
    assert thirds["middle"]["attempted"] == 1
    assert thirds["high_x"]["attempted"] == 1
    assert out["teams"][0]["attempted"] == 3
    empty = pass_completion_by_third([])
    assert empty["attempted"] == 0 and empty["completion_pct"] is None
    assert empty["high_minus_low_completion_pct_points"] is None
    assert all(t["completion_pct"] is None for t in empty["thirds"])
    # The demo result carries the new stat end to end.
    demo = demo_result()
    assert demo["version"] == 57
    assert "pass_completion_by_third" in demo
    assert demo["pass_completion_by_third"]["attempted"] >= 0


def test_pass_completion_by_channel_synthetic():
    from app import pass_completion_by_channel, VERSION
    assert VERSION == 57
    def ev(team, start_y, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [50, start_y]},
                         {"ball": [55, start_y]}]}
    events = []
    # Team 0: safe wide, wasteful central.
    events += [ev(0, 10)] * 8 + [ev(0, 10, "intercepted")] * 2
    events += [ev(0, 34)] * 4 + [ev(0, 34, "intercepted")] * 4
    events += [ev(0, 58)] * 6 + [ev(0, 58, "intercepted")] * 2
    # Team 1: the mirror image, better central than wide.
    events += [ev(1, 10)] * 3 + [ev(1, 10, "intercepted")]
    events += [ev(1, 34)] * 8 + [ev(1, 34, "intercepted")] * 2
    events += [ev(1, 58)] * 3 + [ev(1, 58, "intercepted")]
    events += [ev(0, 34, "unknown"), ev(1, 10, "unknown")]
    out = pass_completion_by_channel(events)
    # Unknown outcomes are excluded, never guessed, so attempted
    # is 44 known outcome passes, not 46 transfers.
    assert out["attempted"] == 44 and out["unknown_excluded"] == 2
    assert out["completed"] == 32 and out["intercepted"] == 12
    assert out["completion_pct"] == 72.7
    assert out["low_y_wide_attempted"] == 14
    assert out["low_y_wide_share_pct"] == 31.8
    assert out["low_y_wide_completion_pct"] == 78.6
    assert out["central_attempted"] == 18
    assert out["central_completion_pct"] == 66.7
    assert out["high_y_wide_attempted"] == 12
    assert out["high_y_wide_completion_pct"] == 75.0
    # Combined wide completes 76.9 percent, so central runs
    # 10.2 points below wide overall.
    assert out["wide_attempted"] == 26
    assert out["wide_completion_pct"] == 76.9
    assert out["central_minus_wide_completion_pct_points"] == -10.2
    team0, team1 = out["teams"]
    # Team 0 completes only 50.0 percent starting central
    # against 77.8 wide, a minus 27.8 point gap its overall
    # 69.2 percent hides. Team 1 runs the other way.
    assert team0["attempted"] == 26 and team0["completion_pct"] == 69.2
    assert team0["central_completion_pct"] == 50.0
    assert team0["wide_completion_pct"] == 77.8
    assert team0["central_minus_wide_completion_pct_points"] == -27.8
    assert team1["attempted"] == 18 and team1["completion_pct"] == 77.8
    assert team1["central_completion_pct"] == 80.0
    assert team1["wide_completion_pct"] == 75.0
    assert team1["central_minus_wide_completion_pct_points"] == 5.0
    # Team 1 wide channels are four attempts each, small
    # samples, and say so. Central is not.
    channels1 = {c["channel"]: c for c in team1["channels"]}
    assert channels1["low_y_wide"]["small_sample"] is True
    assert channels1["high_y_wide"]["small_sample"] is True
    assert channels1["central"]["small_sample"] is False
    # Bands are pitch y only, never left or right.
    assert "never left or right" in out["note"]
    assert "small sample" in out["note"]


def test_pass_completion_by_channel_edges():
    from app import pass_completion_by_channel, demo_result
    def ev(team, start_y, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "path": [{"ball": [50, start_y]},
                         {"ball": [55, start_y]}]}
    # Band edges: exactly 22.7 m starts central, exactly
    # 45.3 m starts high y wide. Unknown team counts overall
    # only, malformed passes are skipped.
    out = pass_completion_by_channel([
        ev(0, 22.6), ev(0, 22.7), ev(0, 45.3), ev(None, 10),
        {"outcome": "completed", "from_team": 0, "path": []},
        {"outcome": "intercepted", "from_team": 0,
         "path": [{"ball": [50, float("nan")]}, {"ball": [55, 34]}]},
    ])
    channels = {c["channel"]: c for c in out["channels"]}
    assert out["attempted"] == 4
    assert channels["low_y_wide"]["attempted"] == 2
    assert channels["central"]["attempted"] == 1
    assert channels["high_y_wide"]["attempted"] == 1
    assert out["teams"][0]["attempted"] == 3
    empty = pass_completion_by_channel([])
    assert empty["attempted"] == 0 and empty["completion_pct"] is None
    assert empty["central_minus_wide_completion_pct_points"] is None
    assert all(c["completion_pct"] is None for c in empty["channels"])
    # The demo result carries the new stat end to end.
    demo = demo_result()
    assert demo["version"] == 57
    assert "pass_completion_by_channel" in demo
    assert demo["pass_completion_by_channel"]["attempted"] >= 0


def test_pass_completion_by_phase_synthetic():
    from app import pass_completion_by_phase, VERSION
    assert VERSION == 57
    def ev(team, t, outcome="completed"):
        return {"outcome": outcome, "from_team": team, "t_start": t}
    events = []
    # 90 second clip, ten attempts per team per phase. Team 0
    # fades 90.0 to 70.0 to 40.0 percent, team 1 improves 50.0
    # to 70.0 to 80.0, and both finish at 66.7 percent overall,
    # so the overall line hides both trends completely.
    for team, counts in [(0, [9, 7, 4]), (1, [5, 7, 8])]:
        for phase, done in enumerate(counts):
            base = phase * 30 + 5
            events += [ev(team, base + i) for i in range(done)]
            events += [ev(team, base + done + i, "intercepted")
                       for i in range(10 - done)]
    events += [ev(0, 10, "unknown"),
               {"outcome": "completed", "from_team": 1}]
    out = pass_completion_by_phase(events, clip_duration_s=90)
    # Unknown outcome and untimed passes are excluded and
    # counted, never guessed, so attempted is 60, not 62.
    assert out["attempted"] == 60
    assert out["unknown_excluded"] == 1
    assert out["untimed_excluded"] == 1
    assert out["completed"] == 40 and out["intercepted"] == 20
    assert out["completion_pct"] == 66.7
    assert out["phase_basis"] == "clip duration"
    assert out["clip_start_s"] == 0.0 and out["clip_end_s"] == 90.0
    # Overall only dips 70.0 to 60.0, a minus 10.0 point gap,
    # because the two teams trend in opposite directions.
    assert out["first_completion_pct"] == 70.0
    assert out["middle_completion_pct"] == 70.0
    assert out["final_completion_pct"] == 60.0
    assert out["final_minus_first_completion_pct_points"] == -10.0
    team0, team1 = out["teams"]
    assert team0["completion_pct"] == 66.7
    assert team0["first_completion_pct"] == 90.0
    assert team0["final_completion_pct"] == 40.0
    assert team0["final_minus_first_completion_pct_points"] == -50.0
    assert team1["completion_pct"] == 66.7
    assert team1["first_completion_pct"] == 50.0
    assert team1["final_completion_pct"] == 80.0
    assert team1["final_minus_first_completion_pct_points"] == 30.0
    # Clip phase is clip time only, never a half or fatigue.
    assert "never a half" in out["note"]
    assert "small sample" in out["note"]


def test_pass_completion_by_phase_edges():
    from app import pass_completion_by_phase, demo_result
    def ev(team, t, outcome="completed"):
        return {"outcome": outcome, "from_team": team, "t_start": t}
    # Phase edges on a 90 second clip: exactly 30 s starts the
    # middle third, exactly 60 s starts the final third.
    # Unknown team counts overall only.
    out = pass_completion_by_phase(
        [ev(0, 29.9), ev(0, 30.0), ev(0, 60.0), ev(None, 10.0),
         ev(0, float("nan")), ev(0, 10.0, "unknown")],
        clip_duration_s=90)
    phases = {p["phase"]: p for p in out["phases"]}
    assert out["attempted"] == 4 and out["untimed_excluded"] == 1
    assert out["unknown_excluded"] == 1
    assert phases["first"]["attempted"] == 2
    assert phases["middle"]["attempted"] == 1
    assert phases["final"]["attempted"] == 1
    assert out["teams"][0]["attempted"] == 3
    # Small phases say so.
    assert phases["middle"]["small_sample"] is True
    # No clip duration: thirds of the first to last timed pass
    # span, and the basis says which was used.
    span = pass_completion_by_phase([ev(0, 10.0), ev(0, 40.0),
                                     ev(1, 70.0, "intercepted")])
    assert span["phase_basis"] == "first to last timed attempted pass"
    assert span["clip_start_s"] == 10.0 and span["clip_end_s"] == 70.0
    assert span["first_attempted"] == 1
    assert span["middle_attempted"] == 1
    assert span["final_attempted"] == 1
    # One moment in time invents no trend.
    single = pass_completion_by_phase([ev(0, 12.0)])
    assert single["first_attempted"] == 1
    assert single["final_minus_first_completion_pct_points"] is None
    empty = pass_completion_by_phase([])
    assert empty["attempted"] == 0 and empty["completion_pct"] is None
    assert empty["final_minus_first_completion_pct_points"] is None
    assert all(p["completion_pct"] is None for p in empty["phases"])
    # The demo result carries the new stat end to end.
    demo = demo_result()
    assert demo["version"] == 57
    assert "pass_completion_by_phase" in demo
    assert demo["pass_completion_by_phase"]["attempted"] >= 0


def test_pass_streaks_synthetic():
    from app import pass_streaks, VERSION
    assert VERSION == 57
    def ev(team, t, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "t_start": t, "t_end": t + 0.5,
                "from": 99, "to": 98}
    events = []
    # Team 0 opens with six in a row. The sender and receiver
    # never chain and one gap is 38 seconds, so v14 possession
    # sequences would split this, but a team streak does not.
    events += [ev(0, t) for t in (0, 1, 2, 40, 41, 42)]
    events += [ev(0, 43, "intercepted")]
    events += [ev(1, t) for t in (44, 45)]
    events += [ev(1, 46, "intercepted")]
    events += [ev(0, t) for t in (47, 48, 49)]
    # A timed unknown outcome breaks the run, so the next team
    # 0 completed pass is a new single pass streak, not a
    # fourth pass stitched across an unseen outcome.
    events += [ev(0, 50, "unknown"), ev(0, 51)]
    events += [ev(1, t) for t in (52, 53, 54, 55)]
    events += [ev(1, 56, "intercepted")]
    events += [ev(1, t) for t in (57, 58)]
    events += [{"outcome": "completed", "from_team": 1},
               ev(None, 59)]
    out = pass_streaks(events)
    # Unknown, untimed, and unknown team passes are excluded
    # and counted, never guessed into a streak.
    assert out["unknown_excluded"] == 1
    assert out["untimed_excluded"] == 1
    assert out["unknown_team_excluded"] == 1
    assert out["completed"] == 18
    assert out["streak_count"] == 6
    assert out["longest_streak"] == 6
    assert out["longest_streak_team"] == 0
    assert out["longest_streak_start_s"] == 0.0
    assert out["longest_streak_end_s"] == 42.5
    assert out["avg_streak_length"] == 3.0
    assert out["five_plus_streaks"] == 1
    assert out["five_plus_passes"] == 6
    assert out["five_plus_share_of_completed_pct"] == 33.3
    assert [d["streaks"] for d in out["distribution"]] == [1, 2, 1, 1, 1]
    assert [d["share_pct"] for d in out["distribution"]] == [
        16.7, 33.3, 16.7, 16.7, 16.7]
    assert out["small_sample"] is False
    team0, team1 = out["teams"]
    assert team0["completed"] == 10 and team0["streak_count"] == 3
    assert team0["longest_streak"] == 6
    assert team0["avg_streak_length"] == 3.33
    assert team0["five_plus_share_of_completed_pct"] == 60.0
    assert [d["streaks"] for d in team0["distribution"]] == [1, 0, 1, 0, 1]
    assert team0["small_sample"] is True
    assert team1["completed"] == 8 and team1["streak_count"] == 3
    assert team1["longest_streak"] == 4
    assert team1["avg_streak_length"] == 2.67
    assert team1["five_plus_streaks"] == 0
    assert team1["five_plus_share_of_completed_pct"] == 0.0
    assert [d["streaks"] for d in team1["distribution"]] == [0, 2, 0, 1, 0]
    assert "no receiver chain" in out["note"]
    assert "can span a stoppage" in out["note"]
    assert "small sample" in out["note"]


def test_pass_streaks_edges():
    from app import pass_streaks, demo_result
    def ev(team, t, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "t_start": t, "t_end": t + 0.5}
    # Input order does not matter, start time does. A completed
    # pass by the other team ends a run and starts its own,
    # and an interception by either team ends a run outright.
    out = pass_streaks([ev(0, 3), ev(0, 1), ev(0, 2),
                        ev(1, 4), ev(1, 5),
                        ev(0, 6, "intercepted"), ev(0, 7)])
    assert out["completed"] == 6 and out["streak_count"] == 3
    assert out["teams"][0]["longest_streak"] == 3
    assert out["teams"][1]["longest_streak"] == 2
    assert out["longest_streak_team"] == 0
    # No completed passes invents no streak.
    empty = pass_streaks([])
    assert empty["completed"] == 0 and empty["streak_count"] == 0
    assert empty["longest_streak"] == 0
    assert empty["longest_streak_team"] is None
    assert empty["avg_streak_length"] is None
    assert empty["five_plus_share_of_completed_pct"] is None
    assert all(d["share_pct"] is None for d in empty["distribution"])
    only_cut = pass_streaks([ev(0, 1, "intercepted"),
                             ev(1, 2, "intercepted")])
    assert only_cut["streak_count"] == 0
    # The demo result carries the new stat end to end.
    demo = demo_result()
    assert demo["version"] == 57
    assert "pass_streaks" in demo
    assert demo["pass_streaks"]["completed"] >= 0


def test_pass_speed_distribution_synthetic():
    from app import pass_speed_distribution, VERSION
    assert VERSION == 57
    def ev(team, speed, outcome="completed"):
        # A 20 m straight line pass taking 20 / speed seconds,
        # so the estimated average speed is exactly speed m/s.
        return {"outcome": outcome, "from_team": team,
                "t_start": 0.0, "t_end": 20.0 / speed,
                "path": [{"ball": [40, 34]}, {"ball": [60, 34]}]}
    events = []
    # Team 0 zips it: median 11.0 m/s, 60.0 percent fast plus.
    # Team 1 rolls it: median 6.0 m/s, 20.0 percent fast plus.
    # Same pass count, very different ball speed.
    events += [ev(0, s) for s in (2, 4, 6, 8, 10, 12, 14, 16, 20, 25)]
    events += [ev(1, s) for s in (3, 3, 4, 4, 6, 6, 8, 9, 11, 13)]
    events += [ev(0, 30, "unknown"), ev(1, 30, "intercepted"),
               {"outcome": "completed", "from_team": 0, "path": []},
               {"outcome": "completed", "from_team": 1,
                "t_start": 5.0, "t_end": 5.0,
                "path": [{"ball": [40, 34]}, {"ball": [60, 34]}]}]
    out = pass_speed_distribution(events)
    # Unknown, intercepted, and unusable passes are excluded
    # and counted, never guessed into a bucket, so the two
    # 30 m/s non completed passes do not become the fastest.
    assert out["unknown_excluded"] == 1
    assert out["intercepted_excluded"] == 1
    assert out["unusable_excluded"] == 2
    assert out["completed_with_speed"] == 20
    assert out["median_speed_mps"] == 8.0
    assert out["mean_speed_mps"] == 9.2
    assert out["fastest_mps"] == 25.0
    assert out["fast_plus_count"] == 8
    assert out["fast_plus_share_pct"] == 40.0
    assert [b["count"] for b in out["buckets"]] == [6, 6, 5, 3]
    assert [b["share_pct"] for b in out["buckets"]] == [
        30.0, 30.0, 25.0, 15.0]
    assert out["small_sample"] is False
    # Buckets under five passes say so.
    assert out["buckets"][3]["small_sample"] is True
    assert out["buckets"][0]["small_sample"] is False
    team0, team1 = out["teams"]
    assert team0["completed_with_speed"] == 10
    assert team0["median_speed_mps"] == 11.0
    assert team0["mean_speed_mps"] == 11.7
    assert team0["fastest_mps"] == 25.0
    assert team0["fast_plus_share_pct"] == 60.0
    assert [b["count"] for b in team0["buckets"]] == [2, 2, 3, 3]
    assert team1["completed_with_speed"] == 10
    assert team1["median_speed_mps"] == 6.0
    assert team1["mean_speed_mps"] == 6.7
    assert team1["fastest_mps"] == 13.0
    assert team1["fast_plus_share_pct"] == 20.0
    assert [b["count"] for b in team1["buckets"]] == [4, 4, 2, 0]
    assert "not peak ball speed" in out["note"]
    assert "small sample" in out["note"]


def test_pass_speed_distribution_edges():
    from app import pass_speed_distribution, demo_result
    def ev(team, speed, outcome="completed"):
        return {"outcome": outcome, "from_team": team,
                "t_start": 0.0, "t_end": 20.0 / speed,
                "path": [{"ball": [40, 34]}, {"ball": [60, 34]}]}
    # Bucket edges: exactly 5 m/s starts medium, exactly 10
    # starts fast, exactly 15 starts very fast. Unknown team
    # counts overall only. Zero movement, negative duration,
    # and nan timing are unusable, not zero speed passes.
    out = pass_speed_distribution([
        ev(0, 5), ev(0, 10), ev(0, 15), ev(None, 4),
        {"outcome": "completed", "from_team": 0,
         "t_start": 0.0, "t_end": 1.0,
         "path": [{"ball": [50, 34]}, {"ball": [50, 34]}]},
        {"outcome": "completed", "from_team": 0,
         "t_start": 2.0, "t_end": 1.0,
         "path": [{"ball": [40, 34]}, {"ball": [60, 34]}]},
        {"outcome": "completed", "from_team": 0,
         "t_start": float("nan"), "t_end": 1.0,
         "path": [{"ball": [40, 34]}, {"ball": [60, 34]}]},
    ])
    assert out["completed_with_speed"] == 4
    assert out["unusable_excluded"] == 3
    assert [b["count"] for b in out["buckets"]] == [1, 1, 1, 1]
    assert out["teams"][0]["completed_with_speed"] == 3
    assert out["teams"][0]["small_sample"] is True
    assert out["teams"][1]["completed_with_speed"] == 0
    # No completed passes invents no speed.
    empty = pass_speed_distribution([])
    assert empty["completed_with_speed"] == 0
    assert empty["median_speed_mps"] is None
    assert empty["mean_speed_mps"] is None
    assert empty["fastest_mps"] is None
    assert empty["fast_plus_share_pct"] is None
    assert all(b["share_pct"] is None for b in empty["buckets"])
    # The demo result carries the new stat end to end.
    demo = demo_result()
    assert demo["version"] == 57
    assert "pass_speed_distribution" in demo
    assert demo["pass_speed_distribution"]["completed_with_speed"] >= 0


def test_team_compactness_synthetic():
    from app import team_compactness, VERSION
    assert VERSION == 57
    def shape(team, cx, scale):
        # Centre player plus four players scale metres away on
        # each axis. Four of five players sit scale metres from
        # the centroid and the centre player sits on it, so the
        # radius is exactly 0.8 * scale. Every player has a
        # nearest teammate exactly scale metres away.
        points = [(cx, 34), (cx - scale, 34), (cx + scale, 34),
                  (cx, 34 - scale), (cx, 34 + scale)]
        return [{"team": team, "pos": [x, y]} for x, y in points]
    frames = []
    for t in range(30):
        # Team 0 starts tight and stretches out over the clip.
        # Team 1 holds one wide shape the whole time.
        scale0 = 10 if t < 10 else 12.5 if t < 20 else 15
        frames.append({"t": float(t),
                       "players": shape(0, 30, scale0)
                       + shape(1, 75, 20)})
    out = team_compactness(frames)
    assert out["frames_total"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    team0, team1 = out["teams"]
    # Team 0 radius runs 8, 10, then 12 m across the thirds.
    assert team0["frames_used"] == 30
    assert team0["frames_excluded_too_few_visible"] == 0
    assert team0["avg_visible_players"] == 5.0
    assert team0["median_radius_m"] == 10.0
    assert team0["mean_radius_m"] == 10.0
    assert team0["tightest_radius_m"] == 8.0
    assert team0["widest_radius_m"] == 12.0
    assert team0["median_nearest_teammate_m"] == 12.5
    assert team0["mean_nearest_teammate_m"] == 12.5
    assert team0["compact_frames"] == 30
    assert team0["compact_frame_share_pct"] == 100.0
    assert team0["first_third_median_radius_m"] == 8.0
    assert team0["final_third_median_radius_m"] == 12.0
    assert team0["final_minus_first_radius_m"] == 4.0
    assert team0["small_sample"] is False
    # Team 1 never changes and never gets compact.
    assert team1["frames_used"] == 30
    assert team1["median_radius_m"] == 16.0
    assert team1["mean_radius_m"] == 16.0
    assert team1["tightest_radius_m"] == 16.0
    assert team1["widest_radius_m"] == 16.0
    assert team1["median_nearest_teammate_m"] == 20.0
    assert team1["compact_frames"] == 0
    assert team1["compact_frame_share_pct"] == 0.0
    assert team1["first_third_median_radius_m"] == 16.0
    assert team1["final_third_median_radius_m"] == 16.0
    assert team1["final_minus_first_radius_m"] == 0.0
    assert "visible tracked players" in out["note"]
    assert "not the whole team" in out["note"]
    assert "small sample" in out["note"]


def test_team_compactness_edges():
    from app import team_compactness, demo_result
    def shape(team, cx, scale):
        points = [(cx, 34), (cx - scale, 34), (cx + scale, 34),
                  (cx, 34 - scale), (cx, 34 + scale)]
        return [{"team": team, "pos": [x, y]} for x, y in points]
    # Exactly five visible players counts, and a radius of
    # exactly 15.0 m (scale 18.75) counts as compact. Team 1
    # has only four visible players in this frame, so its
    # frame is excluded and counted, not measured anyway.
    edge = team_compactness([{
        "t": 0.0,
        "players": shape(0, 30, 18.75) + shape(1, 75, 10)[:4]}])
    assert edge["teams"][0]["frames_used"] == 1
    assert edge["teams"][0]["median_radius_m"] == 15.0
    assert edge["teams"][0]["compact_frames"] == 1
    assert edge["teams"][0]["small_sample"] is True
    # One frame has no time span, so no trend is invented.
    assert edge["teams"][0]["first_third_median_radius_m"] is None
    assert edge["teams"][0]["final_minus_first_radius_m"] is None
    assert edge["teams"][1]["frames_used"] == 0
    assert edge["teams"][1]["frames_excluded_too_few_visible"] == 1
    assert edge["teams"][1]["median_radius_m"] is None
    # Untimed frames, bad positions, and unknown teams are
    # excluded and counted, never guessed into a shape. The
    # bad position drops team 0 to four usable players, so
    # that frame is too few visible as well.
    messy = team_compactness([
        {"players": shape(0, 30, 10)},
        {"t": float("nan"), "players": shape(0, 30, 10)},
        {"t": 1.0, "players": shape(0, 30, 10)[:4] + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 0, "pos": None},
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
    ])
    assert messy["frames_total"] == 3
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 2
    assert messy["unknown_team_excluded"] == 2
    assert messy["teams"][0]["frames_used"] == 0
    assert messy["teams"][0]["frames_excluded_too_few_visible"] == 1
    # No frames invents no shape.
    empty = team_compactness([])
    assert empty["frames_total"] == 0
    for team in empty["teams"]:
        assert team["frames_used"] == 0
        assert team["avg_visible_players"] is None
        assert team["median_radius_m"] is None
        assert team["median_nearest_teammate_m"] is None
        assert team["compact_frame_share_pct"] is None
        assert team["small_sample"] is True
    # The demo result carries the new stat end to end. The
    # demo shows all 11 players per team in all 151 frames.
    demo = demo_result()
    assert demo["version"] == 57
    assert "team_compactness" in demo
    for team in demo["team_compactness"]["teams"]:
        assert team["frames_used"] == 151
        assert team["avg_visible_players"] == 11.0
        assert team["median_radius_m"] > 15.0


def test_team_stretch_synthetic():
    from app import team_stretch, VERSION
    assert VERSION == 57
    def shape(team, cx, length, width):
        # Four corners plus a centre player, so the bounding
        # box is exactly length by width and the area and
        # ratio are exact.
        points = [(cx - length / 2, 34 - width / 2),
                  (cx - length / 2, 34 + width / 2),
                  (cx + length / 2, 34 - width / 2),
                  (cx + length / 2, 34 + width / 2),
                  (cx, 34)]
        return [{"team": team, "pos": [x, y]} for x, y in points]
    frames = []
    for t in range(30):
        # Team 0 stretches out over the clip, length 20 then
        # 32 then 44 m, width 16 then 24 then 32 m. Team 1
        # holds one long wide shape the whole time.
        length0 = 20 if t < 10 else 32 if t < 20 else 44
        width0 = 16 if t < 10 else 24 if t < 20 else 32
        frames.append({"t": float(t),
                       "players": shape(0, 30, length0, width0)
                       + shape(1, 75, 50, 45)})
    out = team_stretch(frames)
    assert out["frames_total"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    team0, team1 = out["teams"]
    assert team0["frames_used"] == 30
    assert team0["frames_excluded_too_few_visible"] == 0
    assert team0["avg_visible_players"] == 5.0
    assert team0["median_length_m"] == 32.0
    assert team0["mean_length_m"] == 32.0
    assert team0["shortest_length_m"] == 20.0
    assert team0["longest_length_m"] == 44.0
    assert team0["median_width_m"] == 24.0
    assert team0["mean_width_m"] == 24.0
    assert team0["narrowest_width_m"] == 16.0
    assert team0["widest_width_m"] == 32.0
    assert team0["median_bbox_area_m2"] == 768.0
    assert team0["median_length_width_ratio"] == 1.3
    # Only the final third reaches the 40 m length cut, and
    # no frame reaches 40 m wide.
    assert team0["length_stretched_frames"] == 10
    assert team0["length_stretched_share_pct"] == 33.3
    assert team0["width_stretched_frames"] == 0
    assert team0["width_stretched_share_pct"] == 0.0
    assert team0["either_stretched_frames"] == 10
    assert team0["either_stretched_share_pct"] == 33.3
    assert team0["first_third_median_length_m"] == 20.0
    assert team0["final_third_median_length_m"] == 44.0
    assert team0["final_minus_first_length_m"] == 24.0
    assert team0["first_third_median_width_m"] == 16.0
    assert team0["final_third_median_width_m"] == 32.0
    assert team0["final_minus_first_width_m"] == 16.0
    assert team0["small_sample"] is False
    # Team 1 never changes and is always stretched both ways.
    assert team1["frames_used"] == 30
    assert team1["median_length_m"] == 50.0
    assert team1["median_width_m"] == 45.0
    assert team1["median_bbox_area_m2"] == 2250.0
    assert team1["median_length_width_ratio"] == 1.1
    assert team1["either_stretched_share_pct"] == 100.0
    assert team1["final_minus_first_length_m"] == 0.0
    assert team1["final_minus_first_width_m"] == 0.0
    assert "visible tracked players" in out["note"]
    assert "not the whole team" in out["note"]
    assert "small sample" in out["note"]


def test_team_stretch_edges():
    from app import team_stretch, demo_result
    def shape(team, cx, length, width):
        points = [(cx - length / 2, 34 - width / 2),
                  (cx - length / 2, 34 + width / 2),
                  (cx + length / 2, 34 - width / 2),
                  (cx + length / 2, 34 + width / 2),
                  (cx, 34)]
        return [{"team": team, "pos": [x, y]} for x, y in points]
    # Exactly five visible players counts, and exactly 40.0 m
    # counts as stretched in both length and width. Team 1
    # has only four visible players, so its frame is
    # excluded and counted, not measured anyway.
    edge = team_stretch([{
        "t": 0.0,
        "players": shape(0, 30, 40, 40) + shape(1, 75, 50, 45)[:4]}])
    assert edge["teams"][0]["frames_used"] == 1
    assert edge["teams"][0]["median_length_m"] == 40.0
    assert edge["teams"][0]["median_width_m"] == 40.0
    assert edge["teams"][0]["either_stretched_frames"] == 1
    assert edge["teams"][0]["small_sample"] is True
    # One frame has no time span, so no trend is invented.
    assert edge["teams"][0]["first_third_median_length_m"] is None
    assert edge["teams"][0]["final_minus_first_length_m"] is None
    assert edge["teams"][1]["frames_used"] == 0
    assert edge["teams"][1]["frames_excluded_too_few_visible"] == 1
    assert edge["teams"][1]["median_length_m"] is None
    # A flat line of players has zero width, so the ratio is
    # unknown, not a divide by zero or an invented number.
    flat = team_stretch([{
        "t": 0.0,
        "players": [{"team": 0, "pos": [10 + 5 * i, 34]}
                    for i in range(5)]}])
    assert flat["teams"][0]["median_width_m"] == 0.0
    assert flat["teams"][0]["median_length_width_ratio"] is None
    # Untimed frames, bad positions, and unknown teams are
    # excluded and counted, never guessed into a shape. The
    # bad positions drop team 0 to four usable players, so
    # that frame is too few visible as well.
    messy = team_stretch([
        {"players": shape(0, 30, 20, 16)},
        {"t": float("nan"), "players": shape(0, 30, 20, 16)},
        {"t": 1.0, "players": shape(0, 30, 20, 16)[:4] + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 0, "pos": None},
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
    ])
    assert messy["frames_total"] == 3
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 2
    assert messy["unknown_team_excluded"] == 2
    assert messy["teams"][0]["frames_used"] == 0
    assert messy["teams"][0]["frames_excluded_too_few_visible"] == 1
    # No frames invents no shape.
    empty = team_stretch([])
    assert empty["frames_total"] == 0
    for team in empty["teams"]:
        assert team["frames_used"] == 0
        assert team["avg_visible_players"] is None
        assert team["median_length_m"] is None
        assert team["median_width_m"] is None
        assert team["either_stretched_share_pct"] is None
        assert team["small_sample"] is True
    # The demo result carries the new stat end to end. The
    # demo shows all 11 players per team in all 151 frames.
    demo = demo_result()
    assert demo["version"] == 57
    assert "team_stretch" in demo
    for team in demo["team_stretch"]["teams"]:
        assert team["frames_used"] == 151
        assert team["avg_visible_players"] == 11.0
        assert team["median_length_m"] > 30.0
        assert team["median_width_m"] > 30.0


def test_team_centroid_synthetic():
    from app import team_centroid, VERSION
    assert VERSION == 57
    def shape(team, cx, cy):
        # Five players symmetric around (cx, cy), so the
        # centroid is exactly (cx, cy) by hand.
        offsets = [(-10, -8), (-10, 8), (10, -8), (10, 8), (0, 0)]
        return [{"team": team, "pos": [cx + dx, cy + dy]}
                for dx, dy in offsets]
    frames = []
    for t in range(30):
        # Team 0 centroid moves up the pitch over the clip,
        # x 20 then 50 then 80 m at y 30 m. Team 1 holds one
        # centroid the whole time, x 60 m, y 40 m.
        cx0 = 20 if t < 10 else 50 if t < 20 else 80
        frames.append({"t": float(t),
                       "players": shape(0, cx0, 30)
                       + shape(1, 60, 40)})
    out = team_centroid(frames)
    assert out["frames_total"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["pitch_length_m"] == 105.0
    assert out["third_width_m"] == 35.0
    team0, team1 = out["teams"]
    assert team0["frames_used"] == 30
    assert team0["frames_excluded_too_few_visible"] == 0
    assert team0["avg_visible_players"] == 5.0
    # Ten frames at each of 20, 50, and 80 m, so the median
    # and mean centroid x are both 50.0 m.
    assert team0["median_centroid_x_m"] == 50.0
    assert team0["mean_centroid_x_m"] == 50.0
    assert team0["median_centroid_y_m"] == 30.0
    assert team0["mean_centroid_y_m"] == 30.0
    # One third of frames in each absolute pitch third.
    assert team0["low_x_third_frames"] == 10
    assert team0["low_x_third_share_pct"] == 33.3
    assert team0["middle_third_frames"] == 10
    assert team0["middle_third_share_pct"] == 33.3
    assert team0["high_x_third_frames"] == 10
    assert team0["high_x_third_share_pct"] == 33.3
    assert team0["first_third_median_centroid_x_m"] == 20.0
    assert team0["final_third_median_centroid_x_m"] == 80.0
    assert team0["final_minus_first_centroid_x_m"] == 60.0
    assert team0["centroid_x_min_m"] == 20.0
    assert team0["centroid_x_max_m"] == 80.0
    assert team0["centroid_x_range_m"] == 60.0
    assert team0["small_sample"] is False
    # Team 1 never moves and sits in the middle third.
    assert team1["frames_used"] == 30
    assert team1["median_centroid_x_m"] == 60.0
    assert team1["median_centroid_y_m"] == 40.0
    assert team1["middle_third_share_pct"] == 100.0
    assert team1["low_x_third_share_pct"] == 0.0
    assert team1["high_x_third_share_pct"] == 0.0
    assert team1["centroid_x_range_m"] == 0.0
    assert team1["final_minus_first_centroid_x_m"] == 0.0
    assert "visible tracked players" in out["note"]
    assert "not team territory" in out["note"]
    assert "direction is not assumed" in out["note"]
    assert "small sample" in out["note"]


def test_team_centroid_edges():
    from app import team_centroid, demo_result
    def shape(team, cx, cy):
        offsets = [(-10, -8), (-10, 8), (10, -8), (10, 8), (0, 0)]
        return [{"team": team, "pos": [cx + dx, cy + dy]}
                for dx, dy in offsets]
    # Exactly five visible players counts. A centroid at
    # exactly 35 m is the middle third and exactly 70 m is
    # the high x third, matching the v15 band edges. Team 1
    # has only four visible players, so its frame is
    # excluded and counted, not measured anyway.
    edge = team_centroid([
        {"t": 0.0, "players": shape(0, 35, 34)
         + shape(1, 60, 40)[:4]},
        {"t": 1.0, "players": shape(0, 70, 34)},
    ])
    assert edge["teams"][0]["frames_used"] == 2
    assert edge["teams"][0]["middle_third_frames"] == 1
    assert edge["teams"][0]["high_x_third_frames"] == 1
    assert edge["teams"][0]["low_x_third_frames"] == 0
    assert edge["teams"][0]["median_centroid_x_m"] == 52.5
    assert edge["teams"][0]["small_sample"] is True
    assert edge["teams"][1]["frames_used"] == 0
    assert edge["teams"][1]["frames_excluded_too_few_visible"] == 2
    assert edge["teams"][1]["median_centroid_x_m"] is None
    # One frame has no time span, so no trend is invented.
    single = team_centroid([{"t": 0.0, "players": shape(0, 20, 34)}])
    assert single["teams"][0]["first_third_median_centroid_x_m"] is None
    assert single["teams"][0]["final_minus_first_centroid_x_m"] is None
    assert single["teams"][0]["centroid_x_range_m"] == 0.0
    # Untimed frames, bad positions, and unknown teams are
    # excluded and counted, never guessed into a centroid.
    # The bad positions drop team 0 to four usable players,
    # so that frame is too few visible as well.
    messy = team_centroid([
        {"players": shape(0, 30, 34)},
        {"t": float("nan"), "players": shape(0, 30, 34)},
        {"t": 1.0, "players": shape(0, 30, 34)[:4] + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 0, "pos": None},
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
    ])
    assert messy["frames_total"] == 3
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 2
    assert messy["unknown_team_excluded"] == 2
    assert messy["teams"][0]["frames_used"] == 0
    assert messy["teams"][0]["frames_excluded_too_few_visible"] == 1
    # No frames invents no centroid.
    empty = team_centroid([])
    assert empty["frames_total"] == 0
    for team in empty["teams"]:
        assert team["frames_used"] == 0
        assert team["avg_visible_players"] is None
        assert team["median_centroid_x_m"] is None
        assert team["median_centroid_y_m"] is None
        assert team["low_x_third_share_pct"] is None
        assert team["centroid_x_range_m"] is None
        assert team["small_sample"] is True
    # The demo result carries the new stat end to end. The
    # demo shows all 11 players per team in all 151 frames.
    demo = demo_result()
    assert demo["version"] == 57
    assert "team_centroid" in demo
    for team in demo["team_centroid"]["teams"]:
        assert team["frames_used"] == 151
        assert team["avg_visible_players"] == 11.0
        assert team["median_centroid_x_m"] is not None
        assert team["median_centroid_y_m"] is not None


def test_opponent_pressure_synthetic():
    from app import opponent_pressure, VERSION
    assert VERSION == 57
    def line(team, x):
        # Five players in a line, 10 m apart in y.
        return [{"team": team, "pos": [x, 14 + 10 * i]}
                for i in range(5)]
    frames = []
    for t in range(30):
        # Team 1 line sits d metres from the team 0 line at
        # the same y values, so every player nearest opponent
        # is the player directly across, exactly d metres.
        # The gap closes over the clip: 8 m, then 4 m, then
        # 1.5 m (tight, under 2 m).
        d = 8 if t < 10 else 4 if t < 20 else 1.5
        frames.append({"t": float(t),
                       "players": line(0, 40) + line(1, 40 + d)})
    out = opponent_pressure(frames)
    assert out["frames_total"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["tight_m"] == 2.0
    assert out["free_m"] == 5.0
    # The setup is symmetric, so both teams read the same.
    # Each team pools 150 player frames: 50 at 8.0 m, 50 at
    # 4.0 m, and 50 at 1.5 m. Median 4.0 m, mean 4.5 m.
    for team in out["teams"]:
        assert team["frames_used"] == 30
        assert team["frames_excluded_too_few_visible"] == 0
        assert team["avg_visible_players"] == 5.0
        assert team["avg_visible_opponents"] == 5.0
        assert team["player_frames"] == 150
        assert team["median_nearest_opponent_m"] == 4.0
        assert team["mean_nearest_opponent_m"] == 4.5
        # Only the 1.5 m block is tight and only the 8.0 m
        # block is free, 50 of 150 player frames each.
        assert team["tight_player_frames"] == 50
        assert team["tight_share_pct"] == 33.3
        assert team["free_player_frames"] == 50
        assert team["free_share_pct"] == 33.3
        assert team["first_third_median_nearest_opponent_m"] == 8.0
        assert team["final_third_median_nearest_opponent_m"] == 1.5
        assert team["final_minus_first_nearest_opponent_m"] == -6.5
        assert team["small_sample"] is False
    assert "visible" in out["note"]
    assert "upper bound" in out["note"]
    assert "ball side" in out["note"]
    assert "small sample" in out["note"]


def test_opponent_pressure_edges():
    from app import opponent_pressure, demo_result
    def line(team, x, count=5):
        return [{"team": team, "pos": [x, 14 + 10 * i]}
                for i in range(count)]
    # Exactly five visible players per team counts. A gap of
    # exactly 2.0 m is not tight (under 2 m) and exactly
    # 5.0 m is not free (over 5 m). Two frames pool five
    # player frames at 2.0 m and five at 5.0 m per team, so
    # the median is 3.5 m with no tight or free shares.
    edge = opponent_pressure([
        {"t": 0.0, "players": line(0, 40) + line(1, 42)},
        {"t": 1.0, "players": line(0, 40) + line(1, 45)},
    ])
    for team in edge["teams"]:
        assert team["frames_used"] == 2
        assert team["player_frames"] == 10
        assert team["median_nearest_opponent_m"] == 3.5
        assert team["tight_share_pct"] == 0.0
        assert team["free_share_pct"] == 0.0
        assert team["small_sample"] is True
    # The two teams can read very differently. Team 0 is a
    # line at x 40. Team 1 has one player 1 m from the
    # middle of that line and four players 50 m away, so
    # team 0 nearest opponent distances are about 20.0,
    # 10.0, 1.0, 10.0, and 20.0 m (median 10.0 m, mean
    # 12.2 m) while team 1 distances are 1.0 m once and
    # 50.0 m four times (median 50.0 m). Each team has one
    # tight and four free player frames.
    asym = opponent_pressure([{"t": 0.0, "players":
        [{"team": 0, "pos": [40, 10 + 10 * i]}
         for i in range(5)]
        + [{"team": 1, "pos": [41, 30]}]
        + [{"team": 1, "pos": [90, y]}
           for y in (10, 20, 40, 50)]}])
    team0, team1 = asym["teams"]
    assert team0["median_nearest_opponent_m"] == 10.0
    assert team0["mean_nearest_opponent_m"] == 12.2
    assert team1["median_nearest_opponent_m"] == 50.0
    for team in (team0, team1):
        assert team["tight_share_pct"] == 20.0
        assert team["free_share_pct"] == 80.0
        # One frame has no time span, so no trend is invented.
        assert team["first_third_median_nearest_opponent_m"] is None
        assert team["final_minus_first_nearest_opponent_m"] is None
    # A frame is excluded for both teams when either team
    # has under five visible players, whichever side is
    # short. Nearest opponent is meaningless when most
    # opponents are off screen.
    short = opponent_pressure([
        {"t": 0.0, "players": line(0, 40) + line(1, 44, 4)},
        {"t": 1.0, "players": line(0, 40, 4) + line(1, 44)},
    ])
    for team in short["teams"]:
        assert team["frames_used"] == 0
        assert team["frames_excluded_too_few_visible"] == 2
        assert team["player_frames"] == 0
        assert team["median_nearest_opponent_m"] is None
        assert team["tight_share_pct"] is None
        assert team["free_share_pct"] is None
    # Untimed frames, bad positions, and unknown teams are
    # excluded and counted, never guessed. The bad positions
    # drop team 0 to four usable players, so that frame is
    # too few visible for both teams as well.
    messy = opponent_pressure([
        {"players": line(0, 40) + line(1, 44)},
        {"t": float("nan"), "players": line(0, 40) + line(1, 44)},
        {"t": 1.0, "players": line(0, 40)[:4] + line(1, 44) + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 0, "pos": None},
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
    ])
    assert messy["frames_total"] == 3
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 2
    assert messy["unknown_team_excluded"] == 2
    for team in messy["teams"]:
        assert team["frames_used"] == 0
        assert team["frames_excluded_too_few_visible"] == 1
    # No frames invents no pressure number.
    empty = opponent_pressure([])
    assert empty["frames_total"] == 0
    for team in empty["teams"]:
        assert team["frames_used"] == 0
        assert team["avg_visible_players"] is None
        assert team["avg_visible_opponents"] is None
        assert team["player_frames"] == 0
        assert team["median_nearest_opponent_m"] is None
        assert team["mean_nearest_opponent_m"] is None
        assert team["tight_share_pct"] is None
        assert team["free_share_pct"] is None
        assert team["small_sample"] is True
    # The demo result carries the new stat end to end. The
    # demo shows all 11 players per team in all 151 frames.
    demo = demo_result()
    assert demo["version"] == 57
    assert "opponent_pressure" in demo
    for team in demo["opponent_pressure"]["teams"]:
        assert team["frames_used"] == 151
        assert team["avg_visible_players"] == 11.0
        assert team["avg_visible_opponents"] == 11.0
        assert team["player_frames"] == 1661
        assert team["median_nearest_opponent_m"] is not None
        assert 0.0 <= team["tight_share_pct"] <= 100.0
        assert 0.0 <= team["free_share_pct"] <= 100.0


def test_teammate_support_synthetic():
    from app import teammate_support, VERSION
    assert VERSION == 57
    def line(team, x, spacing):
        # Five players in a line along y, spacing metres
        # apart, centred on y 34. Every player nearest
        # teammate is a neighbour in the line, exactly
        # spacing metres away, endpoints included.
        return [{"team": team,
                 "pos": [x, 34 + spacing * (i - 2)]}
                for i in range(5)]
    frames = []
    for t in range(30):
        # Both teams tighten up over the clip: spacing
        # 16 m in the first third (isolated, over 15 m),
        # 10 m in the middle, and 4 m in the final third
        # (close support, under 5 m).
        spacing = 16 if t < 10 else 10 if t < 20 else 4
        frames.append({"t": float(t),
                       "players": line(0, 40, spacing)
                       + line(1, 65, spacing)})
    out = teammate_support(frames)
    assert out["frames_total"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["close_m"] == 5.0
    assert out["isolated_m"] == 15.0
    # The setup is symmetric, so both teams read the same.
    # Each team pools 150 player frames: 50 at 16.0 m,
    # 50 at 10.0 m, and 50 at 4.0 m. Median 10.0 m, mean
    # 10.0 m.
    for team in out["teams"]:
        assert team["frames_used"] == 30
        assert team["frames_excluded_too_few_visible"] == 0
        assert team["avg_visible_players"] == 5.0
        assert team["player_frames"] == 150
        assert team["median_support_distance_m"] == 10.0
        assert team["mean_support_distance_m"] == 10.0
        # Only the 4.0 m block is close support and only
        # the 16.0 m block is isolated, 50 of 150 player
        # frames each.
        assert team["close_support_player_frames"] == 50
        assert team["close_support_share_pct"] == 33.3
        assert team["isolated_player_frames"] == 50
        assert team["isolated_share_pct"] == 33.3
        assert team["first_third_median_support_distance_m"] == 16.0
        assert team["final_third_median_support_distance_m"] == 4.0
        assert team["final_minus_first_support_distance_m"] == -12.0
        assert team["small_sample"] is False
    assert "visible" in out["note"]
    assert "upper bound" in out["note"]
    assert "not pass option quality" in out["note"]
    assert "small sample" in out["note"]


def test_teammate_support_edges():
    from app import teammate_support, demo_result
    def line(team, x, spacing=10, count=5):
        return [{"team": team,
                 "pos": [x, 34 + spacing * (i - 2)]}
                for i in range(count)]
    # Exactly five visible players per team counts. A
    # spacing of exactly 5.0 m is not close support (under
    # 5 m) and exactly 15.0 m is not isolated (over 15 m).
    # Two frames pool five player frames at 5.0 m and five
    # at 15.0 m per team, so the median is 10.0 m with no
    # close or isolated shares.
    edge = teammate_support([
        {"t": 0.0, "players": line(0, 40, 5) + line(1, 65, 5)},
        {"t": 1.0, "players": line(0, 40, 15) + line(1, 65, 15)},
    ])
    for team in edge["teams"]:
        assert team["frames_used"] == 2
        assert team["player_frames"] == 10
        assert team["median_support_distance_m"] == 10.0
        assert team["close_support_share_pct"] == 0.0
        assert team["isolated_share_pct"] == 0.0
        assert team["small_sample"] is True
    # The two teams can read very differently in one frame.
    # Team 0 sits at y 10, 13, 30, 50, and 66, so nearest
    # teammate distances by hand are 3.0, 3.0, 17.0, 16.0,
    # and 16.0 m: median 16.0 m, mean 11.0 m, two of five
    # close support and three of five isolated. Team 1 is
    # a plain 10 m line, so every distance is 10.0 m.
    asym = teammate_support([{"t": 0.0, "players":
        [{"team": 0, "pos": [40, y]}
         for y in (10, 13, 30, 50, 66)]
        + line(1, 65, 10)}])
    team0, team1 = asym["teams"]
    assert team0["median_support_distance_m"] == 16.0
    assert team0["mean_support_distance_m"] == 11.0
    assert team0["close_support_share_pct"] == 40.0
    assert team0["isolated_share_pct"] == 60.0
    assert team1["median_support_distance_m"] == 10.0
    assert team1["close_support_share_pct"] == 0.0
    assert team1["isolated_share_pct"] == 0.0
    for team in (team0, team1):
        # One frame has no time span, so no trend is invented.
        assert team["first_third_median_support_distance_m"] is None
        assert team["final_minus_first_support_distance_m"] is None
    # Frames are excluded per team, unlike opponent
    # pressure: when one team has under five visible
    # players, only that team loses the frame and the
    # other team still counts.
    short = teammate_support([
        {"t": 0.0, "players": line(0, 40) + line(1, 65, 10, 4)},
        {"t": 1.0, "players": line(0, 40, 10, 4) + line(1, 65)},
    ])
    for team in short["teams"]:
        assert team["frames_used"] == 1
        assert team["frames_excluded_too_few_visible"] == 1
        assert team["player_frames"] == 5
        assert team["median_support_distance_m"] == 10.0
    # Untimed frames, bad positions, and unknown teams are
    # excluded and counted, never guessed. The bad
    # positions drop team 0 to four usable players, so
    # that frame is too few visible for team 0 only and
    # team 1 still counts it.
    messy = teammate_support([
        {"players": line(0, 40) + line(1, 65)},
        {"t": float("nan"), "players": line(0, 40) + line(1, 65)},
        {"t": 1.0, "players": line(0, 40)[:4] + line(1, 65) + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 0, "pos": None},
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
    ])
    assert messy["frames_total"] == 3
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 2
    assert messy["unknown_team_excluded"] == 2
    assert messy["teams"][0]["frames_used"] == 0
    assert messy["teams"][0]["frames_excluded_too_few_visible"] == 1
    assert messy["teams"][0]["median_support_distance_m"] is None
    assert messy["teams"][1]["frames_used"] == 1
    assert messy["teams"][1]["frames_excluded_too_few_visible"] == 0
    assert messy["teams"][1]["median_support_distance_m"] == 10.0
    # No frames invents no support number.
    empty = teammate_support([])
    assert empty["frames_total"] == 0
    for team in empty["teams"]:
        assert team["frames_used"] == 0
        assert team["avg_visible_players"] is None
        assert team["player_frames"] == 0
        assert team["median_support_distance_m"] is None
        assert team["mean_support_distance_m"] is None
        assert team["close_support_share_pct"] is None
        assert team["isolated_share_pct"] is None
        assert team["small_sample"] is True
    # The demo result carries the new stat end to end. The
    # demo shows all 11 players per team in all 151 frames.
    demo = demo_result()
    assert demo["version"] == 57
    assert "teammate_support" in demo
    for team in demo["teammate_support"]["teams"]:
        assert team["frames_used"] == 151
        assert team["avg_visible_players"] == 11.0
        assert team["player_frames"] == 1661
        assert team["median_support_distance_m"] is not None
        assert 0.0 <= team["close_support_share_pct"] <= 100.0
        assert 0.0 <= team["isolated_share_pct"] <= 100.0


def test_pitch_channel_occupancy_synthetic():
    from app import pitch_channel_occupancy, VERSION
    assert VERSION == 57
    # Six visible players per team in every one of 30
    # frames, fixed y positions, so every count is exact
    # by hand. Channels are exact thirds of the 68 m
    # width: low y under 22.7 m, central 22.7 m to under
    # 45.3 m, high y 45.3 m or more.
    # Team 0 y values 5, 10, 15, 30, 50, 60 give three
    # low y, one central, and two high y per frame.
    # Team 1 y values 10, 25, 34, 40, 55, 62 give one
    # low y, three central, and two high y per frame.
    frames = []
    for t in range(30):
        frames.append({"t": float(t), "players":
            [{"team": 0, "pos": [40, y]}
             for y in (5, 10, 15, 30, 50, 60)]
            + [{"team": 1, "pos": [65, y]}
               for y in (10, 25, 34, 40, 55, 62)]})
    out = pitch_channel_occupancy(frames)
    assert out["frames_total"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["pitch_width_m"] == 68.0
    assert out["channel_width_m"] == 22.7
    assert out["min_visible_players"] == 5
    team0, team1 = out["teams"]
    # Each team pools 180 player frames over 30 frames.
    # Team 0: 90 low y (50.0 percent), 30 central (16.7
    # percent), 60 high y (33.3 percent), dominant low y.
    assert team0["frames_used"] == 30
    assert team0["frames_excluded_too_few_visible"] == 0
    assert team0["avg_visible_players"] == 6.0
    assert team0["player_frames"] == 180
    assert team0["low_y_player_frames"] == 90
    assert team0["low_y_share_pct"] == 50.0
    assert team0["central_player_frames"] == 30
    assert team0["central_share_pct"] == 16.7
    assert team0["high_y_player_frames"] == 60
    assert team0["high_y_share_pct"] == 33.3
    assert team0["dominant_channel"] == "low_y"
    assert team0["dominant_share_pct"] == 50.0
    assert team0["small_sample"] is False
    # Team 1: 30 low y (16.7 percent), 90 central (50.0
    # percent), 60 high y (33.3 percent), dominant
    # central. The two teams read differently, so the
    # per team split is real, not a pooled average.
    assert team1["frames_used"] == 30
    assert team1["frames_excluded_too_few_visible"] == 0
    assert team1["avg_visible_players"] == 6.0
    assert team1["player_frames"] == 180
    assert team1["low_y_player_frames"] == 30
    assert team1["low_y_share_pct"] == 16.7
    assert team1["central_player_frames"] == 90
    assert team1["central_share_pct"] == 50.0
    assert team1["high_y_player_frames"] == 60
    assert team1["high_y_share_pct"] == 33.3
    assert team1["dominant_channel"] == "central"
    assert team1["dominant_share_pct"] == 50.0
    assert team1["small_sample"] is False
    assert "visible" in out["note"]
    assert "not whole team shape" in out["note"]
    assert "camera framing" in out["note"]
    assert "never left or right" in out["note"]
    assert "small sample" in out["note"]


def test_pitch_channel_occupancy_edges():
    from app import pitch_channel_occupancy, demo_result
    def line(team, ys):
        return [{"team": team, "pos": [40, y]} for y in ys]
    # Exactly five visible players per team counts.
    # Boundary y values land in the higher channel:
    # exactly one third of 68 m is central and exactly
    # two thirds is high y. A mapped y just off the
    # pitch still lands in the nearest wide channel, so
    # minus 5 m is low y and 73 m is high y. Both teams
    # use y minus 5, 68/3, 34, 136/3, 73, which is one
    # low y, two central, and two high y player frames:
    # 20.0, 40.0, and 40.0 percent, and the dominant
    # channel is a tie, reported as tied rather than
    # broken by channel order.
    edge = pitch_channel_occupancy([{"t": 0.0, "players":
        line(0, (-5, 68 / 3, 34, 136 / 3, 73))
        + line(1, (-5, 68 / 3, 34, 136 / 3, 73))}])
    for team in edge["teams"]:
        assert team["frames_used"] == 1
        assert team["avg_visible_players"] == 5.0
        assert team["player_frames"] == 5
        assert team["low_y_player_frames"] == 1
        assert team["low_y_share_pct"] == 20.0
        assert team["central_player_frames"] == 2
        assert team["central_share_pct"] == 40.0
        assert team["high_y_player_frames"] == 2
        assert team["high_y_share_pct"] == 40.0
        assert team["dominant_channel"] == "tied"
        assert team["dominant_share_pct"] == 40.0
        assert team["small_sample"] is True
    # Frames are excluded per team, like teammate
    # support: when one team has under five visible
    # players, only that team loses the frame and the
    # other team still counts. Five central players
    # (y 34) give 100.0 percent central.
    short = pitch_channel_occupancy([
        {"t": 0.0, "players": line(0, (34,) * 5)
         + line(1, (34,) * 4)},
        {"t": 1.0, "players": line(0, (34,) * 4)
         + line(1, (34,) * 5)},
    ])
    for team in short["teams"]:
        assert team["frames_used"] == 1
        assert team["frames_excluded_too_few_visible"] == 1
        assert team["player_frames"] == 5
        assert team["central_share_pct"] == 100.0
        assert team["low_y_share_pct"] == 0.0
        assert team["high_y_share_pct"] == 0.0
        assert team["dominant_channel"] == "central"
        assert team["dominant_share_pct"] == 100.0
    # Untimed frames, bad positions, and unknown teams
    # are excluded and counted, never guessed. The bad
    # positions drop team 0 to four usable players, so
    # that frame is too few visible for team 0 only and
    # team 1 still counts it.
    messy = pitch_channel_occupancy([
        {"players": line(0, (34,) * 5) + line(1, (34,) * 5)},
        {"t": float("nan"),
         "players": line(0, (34,) * 5) + line(1, (34,) * 5)},
        {"t": 1.0, "players": line(0, (34,) * 4)
         + line(1, (34,) * 5) + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 0, "pos": None},
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
    ])
    assert messy["frames_total"] == 3
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 2
    assert messy["unknown_team_excluded"] == 2
    assert messy["teams"][0]["frames_used"] == 0
    assert messy["teams"][0][
        "frames_excluded_too_few_visible"] == 1
    assert messy["teams"][0]["central_share_pct"] is None
    assert messy["teams"][0]["dominant_channel"] is None
    assert messy["teams"][1]["frames_used"] == 1
    assert messy["teams"][1][
        "frames_excluded_too_few_visible"] == 0
    assert messy["teams"][1]["central_share_pct"] == 100.0
    # No frames invents no occupancy number.
    empty = pitch_channel_occupancy([])
    assert empty["frames_total"] == 0
    for team in empty["teams"]:
        assert team["frames_used"] == 0
        assert team["avg_visible_players"] is None
        assert team["player_frames"] == 0
        assert team["low_y_share_pct"] is None
        assert team["central_share_pct"] is None
        assert team["high_y_share_pct"] is None
        assert team["dominant_channel"] is None
        assert team["dominant_share_pct"] is None
        assert team["small_sample"] is True
    # The demo result carries the new stat end to end.
    # The demo shows all 11 players per team in all 151
    # frames, and its shape is symmetric across the
    # width, so central is the dominant channel at 45.5
    # percent for both teams.
    demo = demo_result()
    assert demo["version"] == 57
    assert "pitch_channel_occupancy" in demo
    for team in demo["pitch_channel_occupancy"]["teams"]:
        assert team["frames_used"] == 151
        assert team["avg_visible_players"] == 11.0
        assert team["player_frames"] == 1661
        assert team["dominant_channel"] == "central"
        assert team["dominant_share_pct"] == 45.5
        total = (team["low_y_share_pct"]
                 + team["central_share_pct"]
                 + team["high_y_share_pct"])
        assert 99.9 <= total <= 100.1


def test_ball_side_overload_synthetic():
    from app import ball_side_overload, VERSION
    assert VERSION == 57
    # Ball fixed at (50, 34). Near spots are all within
    # 4 m of the ball and far spots are all over 15 m
    # away, so every count is exact by hand. Each team
    # shows six visible players in every frame. Three
    # frame types repeat to 30 frames: 12 frames of
    # team 0 five near against team 1 two near, 8 frames
    # of two against three, and 10 tied frames of four
    # against four.
    near = [(50, 34), (52, 34), (48, 34),
            (50, 36), (50, 32), (54, 34)]
    far = {0: [(10, 10), (10, 58), (5, 34),
               (15, 5), (15, 63)],
           1: [(95, 10), (95, 58), (100, 34),
               (90, 5), (90, 63)]}

    def frame(t, near0, near1):
        players = (
            [{"team": 0, "pos": list(p)}
             for p in near[:near0] + far[0][:6 - near0]]
            + [{"team": 1, "pos": list(p)}
               for p in near[:near1] + far[1][:6 - near1]])
        return {"t": float(t), "players": players,
                "ball": [50, 34]}

    frames = []
    t = 0
    for near0, near1, reps in ((5, 2, 12), (2, 3, 8),
                               (4, 4, 10)):
        for _ in range(reps):
            frames.append(frame(t, near0, near1))
            t += 1
    out = ball_side_overload(frames)
    assert out["frames_total"] == 30
    assert out["frames_used"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["frames_excluded_no_ball"] == 0
    assert out["frames_excluded_bad_ball"] == 0
    assert out["frames_excluded_too_few_visible"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["radius_m"] == 15.0
    assert out["min_visible_players"] == 5
    # Ten of 30 frames are tied at four against four.
    assert out["tied_frames"] == 10
    assert out["tied_share_pct"] == 33.3
    team0, team1 = out["teams"]
    # Team 0 near counts are five in 12 frames, two in
    # 8, and four in 10. Sorted, the middle two of 30
    # are both four, so the median is 4.0. The mean is
    # (60 + 16 + 40) / 30 = 3.9 after rounding. Team 0
    # has strictly more near players in the 12 five
    # against two frames, 40.0 percent.
    assert team0["frames_used"] == 30
    assert team0["avg_visible_players"] == 6.0
    assert team0["median_players_within_radius"] == 4.0
    assert team0["mean_players_within_radius"] == 3.9
    assert team0["overload_frames"] == 12
    assert team0["overload_share_pct"] == 40.0
    assert team0["tied_frames"] == 10
    assert team0["tied_share_pct"] == 33.3
    assert team0["small_sample"] is False
    # Team 1 near counts are two in 12 frames, three in
    # 8, and four in 10. Sorted, the middle two of 30
    # are both three, so the median is 3.0. The mean is
    # (24 + 24 + 40) / 30 = 2.9 after rounding. Team 1
    # has strictly more near players in the 8 two
    # against three frames, 26.7 percent. The two
    # overload shares plus the tied share sum to 100.0.
    assert team1["frames_used"] == 30
    assert team1["avg_visible_players"] == 6.0
    assert team1["median_players_within_radius"] == 3.0
    assert team1["mean_players_within_radius"] == 2.9
    assert team1["overload_frames"] == 8
    assert team1["overload_share_pct"] == 26.7
    assert team1["tied_frames"] == 10
    assert team1["tied_share_pct"] == 33.3
    assert team1["small_sample"] is False
    assert round(team0["overload_share_pct"]
                 + team1["overload_share_pct"]
                 + out["tied_share_pct"], 1) == 100.0
    assert "visible" in out["note"]
    assert "camera framing" in out["note"]
    assert "loads the ball side" in out["note"]
    assert "do not prove possession or control" in out["note"]
    assert "small sample" in out["note"]


def test_ball_side_overload_edges():
    from app import ball_side_overload, demo_result

    def side(team, positions):
        return [{"team": team, "pos": list(p)}
                for p in positions]

    # Exactly five visible players per team counts, and
    # exactly 15 m from the ball counts as within while
    # 15.1 m does not. Ball at (50, 34): team 0 has a
    # player at (65, 34), exactly 15 m away, plus one on
    # the ball and three far away, so two near. Team 1
    # has a player at (65.1, 34), just outside, plus one
    # near and three far away, so one near. Team 0 has
    # the overload in the only used frame.
    edge = ball_side_overload([{
        "t": 0.0, "ball": [50, 34],
        "players": side(0, [(65, 34), (50, 34), (10, 10),
                            (10, 58), (5, 34)])
        + side(1, [(65.1, 34), (52, 34), (95, 10),
                   (95, 58), (100, 34)])}])
    assert edge["frames_used"] == 1
    assert edge["tied_frames"] == 0
    assert edge["tied_share_pct"] == 0.0
    assert edge["teams"][0][
        "median_players_within_radius"] == 2.0
    assert edge["teams"][0][
        "mean_players_within_radius"] == 2.0
    assert edge["teams"][0]["overload_frames"] == 1
    assert edge["teams"][0]["overload_share_pct"] == 100.0
    assert edge["teams"][0]["small_sample"] is True
    assert edge["teams"][1][
        "median_players_within_radius"] == 1.0
    assert edge["teams"][1]["overload_frames"] == 0
    assert edge["teams"][1]["overload_share_pct"] == 0.0
    # A tied frame gives neither team the overload.
    tied = ball_side_overload([{
        "t": 0.0, "ball": [50, 34],
        "players": side(0, [(50, 34), (52, 34), (10, 10),
                            (10, 58), (5, 34)])
        + side(1, [(50, 34), (48, 34), (95, 10),
                   (95, 58), (100, 34)])}])
    assert tied["frames_used"] == 1
    assert tied["tied_frames"] == 1
    assert tied["tied_share_pct"] == 100.0
    for team in tied["teams"]:
        assert team["median_players_within_radius"] == 2.0
        assert team["overload_frames"] == 0
        assert team["overload_share_pct"] == 0.0
        assert team["tied_share_pct"] == 100.0
    # Exclusions are counted by reason, never guessed.
    # Two untimed frames, two frames with no ball (None
    # and a missing key), four frames with a bad ball
    # position (nan, text, too short, and a bool
    # coordinate), and two ball known frames where one
    # team has under five usable visible players. The
    # last of those also carries three bad player
    # positions (nan, None, and a bool coordinate) and
    # two unknown team players. Unlike v34 and v35, a
    # too few visible frame counts for neither team,
    # because the comparison needs both sides visible.
    five0 = side(0, [(50, 34)] * 5)
    five1 = side(1, [(52, 34)] * 5)
    messy = ball_side_overload([
        {"players": five0 + five1, "ball": [50, 34]},
        {"t": float("nan"), "players": five0 + five1,
         "ball": [50, 34]},
        {"t": 0.0, "players": five0 + five1, "ball": None},
        {"t": 1.0, "players": five0 + five1},
        {"t": 2.0, "players": five0 + five1,
         "ball": [float("nan"), 34]},
        {"t": 3.0, "players": five0 + five1,
         "ball": ["x", 34]},
        {"t": 4.0, "players": five0 + five1, "ball": [50]},
        {"t": 5.0, "players": five0 + five1,
         "ball": [True, 34]},
        {"t": 6.0, "ball": [50, 34],
         "players": five0 + side(1, [(52, 34)] * 4)},
        {"t": 7.0, "ball": [50, 34],
         "players": side(0, [(50, 34)] * 4) + five1 + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 0, "pos": None},
            {"team": 0, "pos": [True, 34]},
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
    ])
    assert messy["frames_total"] == 10
    assert messy["frames_used"] == 0
    assert messy["unusable_frames_excluded"] == 2
    assert messy["frames_excluded_no_ball"] == 2
    assert messy["frames_excluded_bad_ball"] == 4
    assert messy["frames_excluded_too_few_visible"] == 2
    assert messy["invalid_position_excluded"] == 3
    assert messy["unknown_team_excluded"] == 2
    assert messy["tied_frames"] == 0
    assert messy["tied_share_pct"] is None
    for team in messy["teams"]:
        assert team["frames_used"] == 0
        assert team["avg_visible_players"] is None
        assert team["median_players_within_radius"] is None
        assert team["mean_players_within_radius"] is None
        assert team["overload_frames"] == 0
        assert team["overload_share_pct"] is None
        assert team["tied_share_pct"] is None
        assert team["small_sample"] is True
    # No frames invents no overload number.
    empty = ball_side_overload([])
    assert empty["frames_total"] == 0
    assert empty["frames_used"] == 0
    assert empty["tied_share_pct"] is None
    for team in empty["teams"]:
        assert team["median_players_within_radius"] is None
        assert team["overload_share_pct"] is None
    # The demo result carries the new stat end to end.
    # The demo has a ball and all 11 players per team in
    # all 151 frames, so every frame is used. Its
    # shapes stay spread out, so the median near count
    # is one player per team.
    demo = demo_result()
    assert demo["version"] == 57
    assert "ball_side_overload" in demo
    demo_overload = demo["ball_side_overload"]
    assert demo_overload["frames_used"] == 151
    assert demo_overload["tied_frames"] == 32
    assert demo_overload["tied_share_pct"] == 21.2
    demo0, demo1 = demo_overload["teams"]
    assert demo0["avg_visible_players"] == 11.0
    assert demo0["median_players_within_radius"] == 1.0
    assert demo0["mean_players_within_radius"] == 1.3
    assert demo0["overload_frames"] == 53
    assert demo0["overload_share_pct"] == 35.1
    assert demo1["avg_visible_players"] == 11.0
    assert demo1["median_players_within_radius"] == 1.0
    assert demo1["mean_players_within_radius"] == 1.6
    assert demo1["overload_frames"] == 66
    assert demo1["overload_share_pct"] == 43.7
    assert round(demo0["overload_share_pct"]
                 + demo1["overload_share_pct"]
                 + demo_overload["tied_share_pct"],
                 1) == 100.0


def test_pitch_third_occupancy_synthetic():
    from app import pitch_third_occupancy, VERSION
    assert VERSION == 57
    # Six visible players per team in every one of 30
    # frames, fixed x positions, so every count is exact
    # by hand. Thirds are 35 m bands on the 105 m pitch:
    # low x under 35 m, middle 35 m to under 70 m, high
    # x 70 m or more.
    # Team 0 x values 10, 20, 30, 40, 60, 80 give three
    # low x, two middle, and one high x per frame.
    # Team 1 x values 25, 45, 65, 75, 85, 95 give one
    # low x, two middle, and three high x per frame.
    frames = []
    for t in range(30):
        frames.append({"t": float(t), "players":
            [{"team": 0, "pos": [x, 34]}
             for x in (10, 20, 30, 40, 60, 80)]
            + [{"team": 1, "pos": [x, 34]}
               for x in (25, 45, 65, 75, 85, 95)]})
    out = pitch_third_occupancy(frames)
    assert out["frames_total"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["pitch_length_m"] == 105.0
    assert out["third_width_m"] == 35.0
    assert out["min_visible_players"] == 5
    team0, team1 = out["teams"]
    # Each team pools 180 player frames over 30 frames.
    # Team 0: 90 low x (50.0 percent), 60 middle (33.3
    # percent), 30 high x (16.7 percent), dominant low
    # x, high minus low gap 16.7 minus 50.0 = minus
    # 33.3 points.
    assert team0["frames_used"] == 30
    assert team0["frames_excluded_too_few_visible"] == 0
    assert team0["avg_visible_players"] == 6.0
    assert team0["player_frames"] == 180
    assert team0["low_x_player_frames"] == 90
    assert team0["low_x_share_pct"] == 50.0
    assert team0["middle_player_frames"] == 60
    assert team0["middle_share_pct"] == 33.3
    assert team0["high_x_player_frames"] == 30
    assert team0["high_x_share_pct"] == 16.7
    assert team0["dominant_third"] == "low_x"
    assert team0["dominant_share_pct"] == 50.0
    assert team0["high_minus_low_share_pct_points"] == -33.3
    assert team0["small_sample"] is False
    # Team 1 is the mirror: 30 low x (16.7 percent), 60
    # middle (33.3 percent), 90 high x (50.0 percent),
    # dominant high x, gap plus 33.3 points. The two
    # teams read differently, so the per team split is
    # real, not a pooled average.
    assert team1["frames_used"] == 30
    assert team1["frames_excluded_too_few_visible"] == 0
    assert team1["avg_visible_players"] == 6.0
    assert team1["player_frames"] == 180
    assert team1["low_x_player_frames"] == 30
    assert team1["low_x_share_pct"] == 16.7
    assert team1["middle_player_frames"] == 60
    assert team1["middle_share_pct"] == 33.3
    assert team1["high_x_player_frames"] == 90
    assert team1["high_x_share_pct"] == 50.0
    assert team1["dominant_third"] == "high_x"
    assert team1["dominant_share_pct"] == 50.0
    assert team1["high_minus_low_share_pct_points"] == 33.3
    assert team1["small_sample"] is False
    assert "visible" in out["note"]
    assert "not whole team shape" in out["note"]
    assert "camera framing" in out["note"]
    assert "never defensive or attacking" in out["note"]
    assert "small sample" in out["note"]


def test_pitch_third_occupancy_edges():
    from app import pitch_third_occupancy, demo_result

    def line(team, xs):
        return [{"team": team, "pos": [x, 34]} for x in xs]

    # Exactly five visible players per team counts.
    # Boundary x values land in the higher third:
    # exactly 35 m is middle and exactly 70 m is high x.
    # A mapped x just off the pitch still lands in the
    # nearest end third, so minus 5 m is low x and 110 m
    # is high x. Both teams use x minus 5, 35, 50, 70,
    # 110, which is one low x, two middle, and two high
    # x player frames: shares 20.0, 40.0, 40.0 percent,
    # a tied dominant third at 40.0 percent, and a high
    # minus low gap of plus 20.0 points.
    edge = pitch_third_occupancy([{
        "t": 0.0,
        "players": line(0, (-5, 35, 50, 70, 110))
        + line(1, (-5, 35, 50, 70, 110))}])
    assert edge["frames_total"] == 1
    for team in edge["teams"]:
        assert team["frames_used"] == 1
        assert team["avg_visible_players"] == 5.0
        assert team["player_frames"] == 5
        assert team["low_x_player_frames"] == 1
        assert team["low_x_share_pct"] == 20.0
        assert team["middle_player_frames"] == 2
        assert team["middle_share_pct"] == 40.0
        assert team["high_x_player_frames"] == 2
        assert team["high_x_share_pct"] == 40.0
        assert team["dominant_third"] == "tied"
        assert team["dominant_share_pct"] == 40.0
        assert team["high_minus_low_share_pct_points"] == 20.0
        assert team["small_sample"] is True
    # A team under five visible players is excluded for
    # that team only, and no share is invented for it,
    # while the other team still counts in the frame.
    short = pitch_third_occupancy([{
        "t": 0.0,
        "players": line(0, (10, 10, 10, 10, 10))
        + line(1, (90, 90, 90, 90))}])
    assert short["teams"][0]["frames_used"] == 1
    assert short["teams"][0]["low_x_share_pct"] == 100.0
    assert short["teams"][0][
        "high_minus_low_share_pct_points"] == -100.0
    assert short["teams"][1]["frames_used"] == 0
    assert short["teams"][1][
        "frames_excluded_too_few_visible"] == 1
    assert short["teams"][1]["avg_visible_players"] is None
    assert short["teams"][1]["player_frames"] == 0
    assert short["teams"][1]["low_x_share_pct"] is None
    assert short["teams"][1]["dominant_third"] is None
    assert short["teams"][1]["dominant_share_pct"] is None
    assert short["teams"][1][
        "high_minus_low_share_pct_points"] is None
    assert short["teams"][1]["small_sample"] is True
    # Exclusions are counted by reason, never guessed.
    # Two untimed frames, three bad player positions
    # (nan, None, and a bool coordinate), and two
    # unknown team players. Each team is too few in one
    # of the two timed frames and counts in the other.
    messy = pitch_third_occupancy([
        {"players": line(0, (10,) * 5) + line(1, (90,) * 5)},
        {"t": float("nan"),
         "players": line(0, (10,) * 5) + line(1, (90,) * 5)},
        {"t": 0.0,
         "players": line(0, (10,) * 5) + line(1, (90,) * 4) + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 0, "pos": None},
            {"team": 0, "pos": [True, 34]},
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
        {"t": 1.0,
         "players": line(0, (10,) * 4) + line(1, (90,) * 5)},
    ])
    assert messy["frames_total"] == 4
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 3
    assert messy["unknown_team_excluded"] == 2
    for team in messy["teams"]:
        assert team["frames_used"] == 1
        assert team["frames_excluded_too_few_visible"] == 1
    assert messy["teams"][0]["low_x_share_pct"] == 100.0
    assert messy["teams"][1]["high_x_share_pct"] == 100.0
    # No frames invents no occupancy number.
    empty = pitch_third_occupancy([])
    assert empty["frames_total"] == 0
    for team in empty["teams"]:
        assert team["frames_used"] == 0
        assert team["low_x_share_pct"] is None
        assert team["dominant_third"] is None
        assert team["high_minus_low_share_pct_points"] is None
    # The demo result carries the new stat end to end.
    # The demo has all 11 players per team in all 151
    # frames, so each team pools 1661 player frames.
    # Its mirrored shapes sit mostly in their own end
    # third, so team 0 is low x dominant and team 1 is
    # high x dominant, with no player frames at the far
    # end for either team. That is a scale check on the
    # maths, not a realistic territory example.
    demo = demo_result()
    assert demo["version"] == 57
    assert "pitch_third_occupancy" in demo
    demo_thirds = demo["pitch_third_occupancy"]
    assert demo_thirds["frames_total"] == 151
    demo0, demo1 = demo_thirds["teams"]
    assert demo0["frames_used"] == 151
    assert demo0["avg_visible_players"] == 11.0
    assert demo0["player_frames"] == 1661
    assert demo0["low_x_player_frames"] == 1166
    assert demo0["low_x_share_pct"] == 70.2
    assert demo0["middle_player_frames"] == 495
    assert demo0["middle_share_pct"] == 29.8
    assert demo0["high_x_player_frames"] == 0
    assert demo0["high_x_share_pct"] == 0.0
    assert demo0["dominant_third"] == "low_x"
    assert demo0["dominant_share_pct"] == 70.2
    assert demo0["high_minus_low_share_pct_points"] == -70.2
    assert demo0["small_sample"] is False
    assert demo1["frames_used"] == 151
    assert demo1["avg_visible_players"] == 11.0
    assert demo1["player_frames"] == 1661
    assert demo1["low_x_player_frames"] == 0
    assert demo1["low_x_share_pct"] == 0.0
    assert demo1["middle_player_frames"] == 481
    assert demo1["middle_share_pct"] == 29.0
    assert demo1["high_x_player_frames"] == 1180
    assert demo1["high_x_share_pct"] == 71.0
    assert demo1["dominant_third"] == "high_x"
    assert demo1["dominant_share_pct"] == 71.0
    assert demo1["high_minus_low_share_pct_points"] == 71.0
    assert demo1["small_sample"] is False


def test_visible_line_gap_synthetic():
    from app import visible_line_gap, VERSION
    assert VERSION == 57
    # Synthetic only. Six visible players per team in
    # every one of 30 frames at fixed x positions, so
    # every gap is exact by hand. Team 0 x values 10,
    # 18, 26, 34, 42, 60 give consecutive gaps 8, 8, 8,
    # 8, 18, so the largest gap is 18 m with midpoint
    # (42 + 60) / 2 = 51 m, disconnected at 15 m or
    # more in all 30 frames. Team 1 x values 20, 28,
    # 36, 44, 52, 60 give five gaps of 8 m, so the
    # largest gap is 8 m, the tie keeps the lowest x
    # gap with midpoint (20 + 28) / 2 = 24 m, and no
    # frame is disconnected.
    frames = []
    for t in range(30):
        frames.append({"t": float(t), "players":
            [{"team": 0, "pos": [x, 34]}
             for x in (10, 18, 26, 34, 42, 60)]
            + [{"team": 1, "pos": [x, 34]}
               for x in (20, 28, 36, 44, 52, 60)]})
    out = visible_line_gap(frames)
    assert out["frames_total"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["min_visible_players"] == 5
    assert out["disconnected_gap_m"] == 15.0
    team0, team1 = out["teams"]
    assert team0["frames_used"] == 30
    assert team0["frames_excluded_too_few_visible"] == 0
    assert team0["avg_visible_players"] == 6.0
    assert team0["median_largest_x_gap_m"] == 18.0
    assert team0["mean_largest_x_gap_m"] == 18.0
    assert team0["widest_largest_x_gap_m"] == 18.0
    assert team0["median_largest_gap_midpoint_x_m"] == 51.0
    assert team0["disconnected_frames"] == 30
    assert team0["disconnected_share_pct"] == 100.0
    assert team0["small_sample"] is False
    assert team1["frames_used"] == 30
    assert team1["frames_excluded_too_few_visible"] == 0
    assert team1["avg_visible_players"] == 6.0
    assert team1["median_largest_x_gap_m"] == 8.0
    assert team1["mean_largest_x_gap_m"] == 8.0
    assert team1["widest_largest_x_gap_m"] == 8.0
    assert team1["median_largest_gap_midpoint_x_m"] == 24.0
    assert team1["disconnected_frames"] == 0
    assert team1["disconnected_share_pct"] == 0.0
    assert team1["small_sample"] is False
    assert "upper bound" in out["note"]
    assert "camera framing" in out["note"]
    assert "not real lines" in out["note"]
    assert "small sample" in out["note"]


def test_visible_line_gap_edges():
    from app import visible_line_gap, demo_result

    def line(team, xs):
        return [{"team": team, "pos": [x, 34]} for x in xs]

    # Exactly five visible players per team counts.
    # Both teams use x 10, 25, 40, 50, 60, giving gaps
    # 15, 15, 10, 10. Exactly 15 m counts as
    # disconnected, and the tied largest gaps keep the
    # lowest x one, midpoint (10 + 25) / 2 = 17.5 m.
    edge = visible_line_gap([{
        "t": 0.0,
        "players": line(0, (10, 25, 40, 50, 60))
        + line(1, (10, 25, 40, 50, 60))}])
    assert edge["frames_total"] == 1
    for team in edge["teams"]:
        assert team["frames_used"] == 1
        assert team["avg_visible_players"] == 5.0
        assert team["median_largest_x_gap_m"] == 15.0
        assert team["mean_largest_x_gap_m"] == 15.0
        assert team["widest_largest_x_gap_m"] == 15.0
        assert team["median_largest_gap_midpoint_x_m"] == 17.5
        assert team["disconnected_frames"] == 1
        assert team["disconnected_share_pct"] == 100.0
        assert team["small_sample"] is True
    # A team under five visible players is excluded for
    # that team only, and no gap is invented for it,
    # while the other team still counts in the frame.
    # Team 0 x values 10, 20, 30, 40, 50 give four gaps
    # of 10 m, midpoint of the first gap 15 m.
    short = visible_line_gap([{
        "t": 0.0,
        "players": line(0, (10, 20, 30, 40, 50))
        + line(1, (60, 70, 80, 90))}])
    assert short["teams"][0]["frames_used"] == 1
    assert short["teams"][0]["median_largest_x_gap_m"] == 10.0
    assert short["teams"][0][
        "median_largest_gap_midpoint_x_m"] == 15.0
    assert short["teams"][0]["disconnected_share_pct"] == 0.0
    assert short["teams"][1]["frames_used"] == 0
    assert short["teams"][1][
        "frames_excluded_too_few_visible"] == 1
    assert short["teams"][1]["avg_visible_players"] is None
    assert short["teams"][1]["median_largest_x_gap_m"] is None
    assert short["teams"][1]["mean_largest_x_gap_m"] is None
    assert short["teams"][1]["widest_largest_x_gap_m"] is None
    assert short["teams"][1][
        "median_largest_gap_midpoint_x_m"] is None
    assert short["teams"][1]["disconnected_frames"] == 0
    assert short["teams"][1]["disconnected_share_pct"] is None
    assert short["teams"][1]["small_sample"] is True
    # Exclusions are counted by reason, never guessed.
    # Two untimed frames, three bad player positions
    # (nan, None, and a bool coordinate), and two
    # unknown team players. Each team is too few in one
    # of the two timed frames and counts in the other.
    messy = visible_line_gap([
        {"players": line(0, (10,) * 5) + line(1, (90,) * 5)},
        {"t": float("nan"),
         "players": line(0, (10,) * 5) + line(1, (90,) * 5)},
        {"t": 0.0,
         "players": line(0, (10,) * 5) + line(1, (90,) * 4) + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 0, "pos": None},
            {"team": 0, "pos": [True, 34]},
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
        {"t": 1.0,
         "players": line(0, (10,) * 4) + line(1, (90,) * 5)},
    ])
    assert messy["frames_total"] == 4
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 3
    assert messy["unknown_team_excluded"] == 2
    for team in messy["teams"]:
        assert team["frames_used"] == 1
        assert team["frames_excluded_too_few_visible"] == 1
        # All five visible players share one x value, so
        # every consecutive gap is 0 m.
        assert team["median_largest_x_gap_m"] == 0.0
        assert team["disconnected_share_pct"] == 0.0
    # No frames invents no gap number.
    empty = visible_line_gap([])
    assert empty["frames_total"] == 0
    for team in empty["teams"]:
        assert team["frames_used"] == 0
        assert team["median_largest_x_gap_m"] is None
        assert team["disconnected_share_pct"] is None
    # The demo result carries the new stat end to end.
    # The demo has all 11 players per team in all 151
    # frames. Its mirrored shapes give both teams a
    # median and mean largest gap of 12.6 m, widest
    # 13.6 m, and no disconnected frames, with median
    # midpoints mirrored around the centre spot. That
    # is a scale check on the maths, not a realistic
    # shape example.
    demo = demo_result()
    assert demo["version"] == 57
    assert "visible_line_gap" in demo
    demo_gap = demo["visible_line_gap"]
    assert demo_gap["frames_total"] == 151
    demo0, demo1 = demo_gap["teams"]
    for team in (demo0, demo1):
        assert team["frames_used"] == 151
        assert team["avg_visible_players"] == 11.0
        assert team["median_largest_x_gap_m"] == 12.6
        assert team["mean_largest_x_gap_m"] == 12.6
        assert team["widest_largest_x_gap_m"] == 13.6
        assert team["disconnected_frames"] == 0
        assert team["disconnected_share_pct"] == 0.0
        assert team["small_sample"] is False
    assert demo0["median_largest_gap_midpoint_x_m"] == 39.3
    assert demo1["median_largest_gap_midpoint_x_m"] == 67.3


def test_visible_centroid_separation_synthetic():
    from app import visible_centroid_separation, VERSION
    assert VERSION == 57
    # Synthetic only. Five visible players per team in
    # every one of 30 frames, placed symmetrically around
    # a stated centre with offsets (-2, 0), (2, 0),
    # (0, -2), (0, 2), (0, 0), so each team centroid is
    # exactly that centre by hand. Ten frames have
    # centres (40, 34) and (46, 42): x split 6, y split
    # 8, separation sqrt(36 + 64) = 10 m exactly, which
    # does not count as close because the rule is under
    # 10 m. Ten frames have centres (40, 34) and
    # (43, 38): x split 3, y split 4, separation 5 m,
    # close. Ten frames have centres (30, 20) and
    # (42, 36): x split 12, y split 16, separation
    # sqrt(144 + 256) = 20 m, not close. Separations are
    # ten each of 5, 10, and 20, so the median is the
    # average of the 15th and 16th sorted values, both
    # 10, the mean is 350 / 30 = 11.7 rounded, the
    # smallest is 5, the largest is 20, and the close
    # share is 10 of 30 frames, 33.3 percent. X splits
    # are ten each of 3, 6, and 12, median 6, mean
    # 210 / 30 = 7.0. Y splits are ten each of 4, 8, and
    # 16, median 8, mean 280 / 30 = 9.3 rounded.
    offsets = [(-2, 0), (2, 0), (0, -2), (0, 2), (0, 0)]

    def team(team_id, centre):
        return [{"team": team_id,
                 "pos": [centre[0] + dx, centre[1] + dy]}
                for dx, dy in offsets]

    frames = []
    for centre0, centre1 in (((40, 34), (46, 42)),
                             ((40, 34), (43, 38)),
                             ((30, 20), (42, 36))):
        for _ in range(10):
            frames.append({
                "t": float(len(frames)),
                "players": team(0, centre0)
                + team(1, centre1)})
    out = visible_centroid_separation(frames)
    assert out["frames_total"] == 30
    assert out["frames_used"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["frames_excluded_too_few_visible"] == 0
    assert out["frames_excluded_too_few_team0"] == 0
    assert out["frames_excluded_too_few_team1"] == 0
    assert out["min_visible_players"] == 5
    assert out["close_separation_m"] == 10.0
    assert out["avg_visible_players_team0"] == 5.0
    assert out["avg_visible_players_team1"] == 5.0
    assert out["median_separation_m"] == 10.0
    assert out["mean_separation_m"] == 11.7
    assert out["min_separation_m"] == 5.0
    assert out["max_separation_m"] == 20.0
    assert out["median_x_separation_m"] == 6.0
    assert out["mean_x_separation_m"] == 7.0
    assert out["median_y_separation_m"] == 8.0
    assert out["mean_y_separation_m"] == 9.3
    assert out["close_frames"] == 10
    assert out["close_share_pct"] == 33.3
    assert out["small_sample"] is False
    assert "camera crop" in out["note"]
    assert "not team shape quality" in out["note"]
    assert "no player is" in out["note"]
    assert "Exactly 10 m" in out["note"]
    assert "small sample" in out["note"]


def test_visible_centroid_separation_edges():
    from app import visible_centroid_separation, demo_result

    def blob(team_id, count, point):
        return [{"team": team_id, "pos": list(point)}
                for _ in range(count)]

    # Exactly five visible players per team counts, and
    # identical centroids give zero separation, which is
    # under 10 m and so counts as close.
    same = visible_centroid_separation([{
        "t": 0.0,
        "players": blob(0, 5, (50, 34))
        + blob(1, 5, (50, 34))}])
    assert same["frames_used"] == 1
    assert same["median_separation_m"] == 0.0
    assert same["mean_separation_m"] == 0.0
    assert same["min_separation_m"] == 0.0
    assert same["max_separation_m"] == 0.0
    assert same["median_x_separation_m"] == 0.0
    assert same["median_y_separation_m"] == 0.0
    assert same["close_frames"] == 1
    assert same["close_share_pct"] == 100.0
    assert same["small_sample"] is True
    # Exclusions are counted by cause, never guessed.
    # Two untimed frames, four bad player entries (nan
    # position, None position, a bool coordinate, and a
    # non dict entry), and two unknown team players. One
    # timed frame has team 1 too few only, one timed
    # frame has both teams too few, and one timed frame
    # is usable with centroids (40, 34) and (46, 42),
    # so x split 6, y split 8, separation exactly 10 m,
    # which is not close.
    messy = visible_centroid_separation([
        {"players": blob(0, 5, (40, 34))
         + blob(1, 5, (46, 42))},
        {"t": float("nan"),
         "players": blob(0, 5, (40, 34))
         + blob(1, 5, (46, 42))},
        {"t": 0.0,
         "players": blob(0, 5, (40, 34))
         + blob(1, 4, (46, 42)) + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 1, "pos": None},
            {"team": 0, "pos": [True, 34]},
            "not a player",
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
        {"t": 1.0,
         "players": blob(0, 4, (40, 34))
         + blob(1, 4, (46, 42))},
        {"t": 2.0,
         "players": blob(0, 5, (40, 34))
         + blob(1, 5, (46, 42))},
    ])
    assert messy["frames_total"] == 5
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 4
    assert messy["unknown_team_excluded"] == 2
    assert messy["frames_excluded_too_few_visible"] == 2
    assert messy["frames_excluded_too_few_team0"] == 1
    assert messy["frames_excluded_too_few_team1"] == 2
    assert messy["frames_used"] == 1
    assert messy["avg_visible_players_team0"] == 5.0
    assert messy["avg_visible_players_team1"] == 5.0
    assert messy["median_separation_m"] == 10.0
    assert messy["mean_separation_m"] == 10.0
    assert messy["min_separation_m"] == 10.0
    assert messy["max_separation_m"] == 10.0
    assert messy["median_x_separation_m"] == 6.0
    assert messy["mean_x_separation_m"] == 6.0
    assert messy["median_y_separation_m"] == 8.0
    assert messy["mean_y_separation_m"] == 8.0
    assert messy["close_frames"] == 0
    assert messy["close_share_pct"] == 0.0
    assert messy["small_sample"] is True
    # No frames invents no separation number.
    for empty in (visible_centroid_separation([]),
                  visible_centroid_separation(None)):
        assert empty["frames_total"] == 0
        assert empty["frames_used"] == 0
        assert empty["avg_visible_players_team0"] is None
        assert empty["avg_visible_players_team1"] is None
        assert empty["median_separation_m"] is None
        assert empty["mean_separation_m"] is None
        assert empty["min_separation_m"] is None
        assert empty["max_separation_m"] is None
        assert empty["median_x_separation_m"] is None
        assert empty["median_y_separation_m"] is None
        assert empty["close_frames"] == 0
        assert empty["close_share_pct"] is None
        assert empty["small_sample"] is True
    # The demo result carries the new stat end to end.
    # The demo has all 11 players per team in all 151
    # frames with mirrored shapes, so the centroids sit
    # about 49.7 m apart in x with almost no y split.
    # That is a scale check on the maths, not a
    # realistic shape example.
    demo = demo_result()
    assert demo["version"] == 57
    assert "visible_centroid_separation" in demo
    demo_sep = demo["visible_centroid_separation"]
    assert demo_sep["frames_total"] == 151
    assert demo_sep["frames_used"] == 151
    assert demo_sep["avg_visible_players_team0"] == 11.0
    assert demo_sep["avg_visible_players_team1"] == 11.0
    assert demo_sep["median_separation_m"] == 49.7
    assert demo_sep["mean_separation_m"] == 49.7
    assert demo_sep["min_separation_m"] == 49.4
    assert demo_sep["max_separation_m"] == 50.1
    assert demo_sep["median_x_separation_m"] == 49.7
    assert demo_sep["mean_x_separation_m"] == 49.7
    assert demo_sep["median_y_separation_m"] == 0.1
    assert demo_sep["mean_y_separation_m"] == 0.1
    assert demo_sep["close_frames"] == 0
    assert demo_sep["close_share_pct"] == 0.0
    assert demo_sep["small_sample"] is False


def test_visible_hull_area_synthetic():
    from app import visible_hull_area, VERSION
    assert VERSION == 57
    # Synthetic only. Five visible players per team in
    # every one of 30 frames: four rectangle corners
    # plus the centre, so the hull is the rectangle and
    # its area is width times height by hand, with four
    # hull vertices because the centre is interior.
    # Team 0 rectangles are 20 by 10, 30 by 20, and
    # 40 by 25 for ten frames each, areas 200, 600, and
    # 1000. The median is the average of the 15th and
    # 16th sorted areas, both 600, the mean is
    # 18000 / 30 = 600, smallest 200, largest 1000, and
    # only the 200 frames are under 500, so the compact
    # share is 10 of 30, 33.3 percent. Team 1 rectangles
    # are 10 by 10, 20 by 25, and 30 by 30, areas 100,
    # 500, and 900. Median and mean are both 500,
    # smallest 100, largest 900, and exactly 500 does
    # not count as compact, so again only 10 of 30
    # frames, 33.3 percent, are compact.
    def rect(team, x0, y0, x1, y1):
        points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1),
                  ((x0 + x1) / 2, (y0 + y1) / 2)]
        return [{"team": team, "pos": [x, y]}
                for x, y in points]

    frames = []
    for box0, box1 in (((20, 20, 40, 30), (60, 20, 70, 30)),
                       ((20, 20, 50, 40), (60, 20, 80, 45)),
                       ((20, 20, 60, 45), (60, 20, 90, 50))):
        for _ in range(10):
            frames.append({
                "t": float(len(frames)),
                "players": rect(0, *box0) + rect(1, *box1)})
    out = visible_hull_area(frames)
    assert out["frames_total"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["min_visible_players"] == 5
    assert out["compact_area_m2"] == 500.0
    team0, team1 = out["teams"]
    assert team0["frames_used"] == 30
    assert team0["frames_excluded_too_few_visible"] == 0
    assert team0["avg_visible_players"] == 5.0
    assert team0["median_hull_area_m2"] == 600.0
    assert team0["mean_hull_area_m2"] == 600.0
    assert team0["min_hull_area_m2"] == 200.0
    assert team0["max_hull_area_m2"] == 1000.0
    assert team0["avg_hull_vertices"] == 4.0
    assert team0["compact_frames"] == 10
    assert team0["compact_share_pct"] == 33.3
    assert team0["small_sample"] is False
    assert team1["frames_used"] == 30
    assert team1["frames_excluded_too_few_visible"] == 0
    assert team1["avg_visible_players"] == 5.0
    assert team1["median_hull_area_m2"] == 500.0
    assert team1["mean_hull_area_m2"] == 500.0
    assert team1["min_hull_area_m2"] == 100.0
    assert team1["max_hull_area_m2"] == 900.0
    assert team1["avg_hull_vertices"] == 4.0
    assert team1["compact_frames"] == 10
    assert team1["compact_share_pct"] == 33.3
    assert team1["small_sample"] is False
    assert "lower bound" in out["note"]
    assert "camera crop" in out["note"]
    assert "not shape quality" in out["note"]
    assert "Exactly 500" in out["note"]
    assert "small sample" in out["note"]


def test_visible_hull_area_edges():
    from app import visible_hull_area, demo_result

    def players(team, points):
        return [{"team": team, "pos": list(point)}
                for point in points]

    # Exactly five visible players per team counts.
    # Team 0 is five players on one line, x 10 to 50 at
    # y 34, so the hull is the segment between the end
    # points: area 0, two vertices, compact. Team 1 is
    # five players at one point, so area 0 with one
    # vertex, also compact. No shape is invented.
    flat = visible_hull_area([{
        "t": 0.0,
        "players": players(
            0, [(10, 34), (20, 34), (30, 34), (40, 34),
                (50, 34)])
        + players(1, [(70, 34)] * 5)}])
    assert flat["frames_total"] == 1
    assert flat["teams"][0]["frames_used"] == 1
    assert flat["teams"][0]["median_hull_area_m2"] == 0.0
    assert flat["teams"][0]["avg_hull_vertices"] == 2.0
    assert flat["teams"][0]["compact_share_pct"] == 100.0
    assert flat["teams"][0]["small_sample"] is True
    assert flat["teams"][1]["frames_used"] == 1
    assert flat["teams"][1]["median_hull_area_m2"] == 0.0
    assert flat["teams"][1]["avg_hull_vertices"] == 1.0
    assert flat["teams"][1]["compact_share_pct"] == 100.0
    # A player exactly on a hull edge is not a vertex
    # and an interior player is not a vertex. Team 0 is
    # a 20 by 10 rectangle, area 200, plus the midpoint
    # of its bottom edge and its centre: six visible
    # players, still four vertices and area 200. Team 1
    # has only four visible players, so it is excluded
    # for that team only and no area is invented, while
    # team 0 still counts in the same frame.
    edge = visible_hull_area([{
        "t": 0.0,
        "players": players(
            0, [(20, 20), (40, 20), (40, 30), (20, 30),
                (30, 20), (30, 25)])
        + players(1, [(60, 20), (80, 20), (80, 30),
                      (60, 30)])}])
    assert edge["teams"][0]["frames_used"] == 1
    assert edge["teams"][0]["avg_visible_players"] == 6.0
    assert edge["teams"][0]["median_hull_area_m2"] == 200.0
    assert edge["teams"][0]["avg_hull_vertices"] == 4.0
    assert edge["teams"][1]["frames_used"] == 0
    assert edge["teams"][1][
        "frames_excluded_too_few_visible"] == 1
    assert edge["teams"][1]["avg_visible_players"] is None
    assert edge["teams"][1]["median_hull_area_m2"] is None
    assert edge["teams"][1]["mean_hull_area_m2"] is None
    assert edge["teams"][1]["min_hull_area_m2"] is None
    assert edge["teams"][1]["max_hull_area_m2"] is None
    assert edge["teams"][1]["avg_hull_vertices"] is None
    assert edge["teams"][1]["compact_frames"] == 0
    assert edge["teams"][1]["compact_share_pct"] is None
    assert edge["teams"][1]["small_sample"] is True
    # Exclusions are counted by cause, never guessed.
    # Two untimed frames, four bad player entries (nan
    # position, None position, a bool coordinate, and a
    # non dict entry), and two unknown team players.
    # Each team is too few in one of the two timed
    # frames and counts in the other, where all five
    # visible players share one point, so area is 0.
    messy = visible_hull_area([
        {"players": players(0, [(10, 34)] * 5)
         + players(1, [(90, 34)] * 5)},
        {"t": float("nan"),
         "players": players(0, [(10, 34)] * 5)
         + players(1, [(90, 34)] * 5)},
        {"t": 0.0,
         "players": players(0, [(10, 34)] * 5)
         + players(1, [(90, 34)] * 4) + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 1, "pos": None},
            {"team": 0, "pos": [True, 34]},
            "not a player",
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
        {"t": 1.0,
         "players": players(0, [(10, 34)] * 4)
         + players(1, [(90, 34)] * 5)},
    ])
    assert messy["frames_total"] == 4
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 4
    assert messy["unknown_team_excluded"] == 2
    for team in messy["teams"]:
        assert team["frames_used"] == 1
        assert team["frames_excluded_too_few_visible"] == 1
        assert team["median_hull_area_m2"] == 0.0
        assert team["avg_hull_vertices"] == 1.0
        assert team["compact_share_pct"] == 100.0
    # No frames invents no hull number.
    for empty in (visible_hull_area([]),
                  visible_hull_area(None)):
        assert empty["frames_total"] == 0
        for team in empty["teams"]:
            assert team["frames_used"] == 0
            assert team["avg_visible_players"] is None
            assert team["median_hull_area_m2"] is None
            assert team["mean_hull_area_m2"] is None
            assert team["avg_hull_vertices"] is None
            assert team["compact_frames"] == 0
            assert team["compact_share_pct"] is None
            assert team["small_sample"] is True
    # The demo result carries the new stat end to end.
    # The demo has all 11 players per team in all 151
    # frames with mirrored shapes, so both teams enclose
    # about 1620 square metres with six hull vertices
    # on average and no compact frames. That is a scale
    # check on the maths, not a realistic shape example.
    demo = demo_result()
    assert demo["version"] == 57
    assert "visible_hull_area" in demo
    demo_hull = demo["visible_hull_area"]
    assert demo_hull["frames_total"] == 151
    demo0, demo1 = demo_hull["teams"]
    for team in (demo0, demo1):
        assert team["frames_used"] == 151
        assert team["avg_visible_players"] == 11.0
        assert team["avg_hull_vertices"] == 6.0
        assert team["compact_frames"] == 0
        assert team["compact_share_pct"] == 0.0
        assert team["small_sample"] is False
    assert demo0["median_hull_area_m2"] == 1620.2
    assert demo0["mean_hull_area_m2"] == 1619.6
    assert demo0["min_hull_area_m2"] == 1578.2
    assert demo0["max_hull_area_m2"] == 1673.9
    assert demo1["median_hull_area_m2"] == 1619.2
    assert demo1["mean_hull_area_m2"] == 1618.5
    assert demo1["min_hull_area_m2"] == 1582.3
    assert demo1["max_hull_area_m2"] == 1657.6


def test_visible_core_spread_synthetic():
    from app import visible_core_spread, VERSION
    assert VERSION == 57
    # Synthetic only. Five visible players per team in
    # every one of 30 frames. With five sorted values the
    # quartile ranks are 0.25 * 4 = 1 and 0.75 * 4 = 3,
    # so the first quartile is the second sorted value
    # and the third quartile is the fourth, and core
    # spread is fourth minus second on each axis.
    # Team 0, ten frames each: x 10,20,30,40,50 gives
    # core x 40 - 20 = 20, exactly on the stretched
    # boundary, and y 10,20,30,40,50 gives core y 20.
    # x 10,15,30,45,50 gives core x 45 - 15 = 30 and
    # y 10,15,30,35,50 gives core y 35 - 15 = 20.
    # x 20,25,30,35,40 gives core x 35 - 25 = 10 and
    # y 20,25,30,35,40 gives core y 10. Core x values
    # are 20, 30, and 10 for ten frames each, so the
    # median is the average of the 15th and 16th sorted
    # values, both 20, the mean is 600 / 30 = 20,
    # smallest 10, largest 30, and exactly 20 counts as
    # stretched, so 20 of 30 frames, 66.7 percent, are
    # stretched. Core y median is 20 and the mean is
    # 500 / 30 = 16.7 rounded. First quartile x values
    # are 20, 15, and 25, median 20. Third quartile x
    # values are 40, 45, and 35, median 40.
    # Team 1, ten frames each: x 60,65,70,75,80 gives
    # core x 10, x 50,60,70,80,90 gives core x 20
    # exactly, and x 40,55,70,85,100 gives core x 30,
    # so median and mean core x are both 20, smallest
    # 10, largest 30, and 20 of 30 frames, 66.7
    # percent, are stretched. Every team 1 y set has
    # core y 20, so median and mean core y are 20.
    # First quartile x values are 65, 60, and 55, median
    # 60. Third quartile x values are 75, 80, and 85,
    # median 80.
    def players(team, xs, ys):
        return [{"team": team, "pos": [x, y]}
                for x, y in zip(xs, ys)]

    sets = (
        (([10, 20, 30, 40, 50], [10, 20, 30, 40, 50]),
         ([60, 65, 70, 75, 80], [10, 20, 30, 40, 50])),
        (([10, 15, 30, 45, 50], [10, 15, 30, 35, 50]),
         ([50, 60, 70, 80, 90], [5, 15, 25, 35, 45])),
        (([20, 25, 30, 35, 40], [20, 25, 30, 35, 40]),
         ([40, 55, 70, 85, 100], [0, 10, 20, 30, 40])),
    )
    frames = []
    for (xs0, ys0), (xs1, ys1) in sets:
        for _ in range(10):
            frames.append({
                "t": float(len(frames)),
                "players": players(0, xs0, ys0)
                + players(1, xs1, ys1)})
    out = visible_core_spread(frames)
    assert out["frames_total"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["min_visible_players"] == 5
    assert out["stretched_core_x_m"] == 20.0
    team0, team1 = out["teams"]
    assert team0["frames_used"] == 30
    assert team0["frames_excluded_too_few_visible"] == 0
    assert team0["avg_visible_players"] == 5.0
    assert team0["median_core_x_spread_m"] == 20.0
    assert team0["mean_core_x_spread_m"] == 20.0
    assert team0["min_core_x_spread_m"] == 10.0
    assert team0["max_core_x_spread_m"] == 30.0
    assert team0["median_core_y_spread_m"] == 20.0
    assert team0["mean_core_y_spread_m"] == 16.7
    assert team0["median_q1_x_m"] == 20.0
    assert team0["median_q3_x_m"] == 40.0
    assert team0["stretched_core_frames"] == 20
    assert team0["stretched_core_share_pct"] == 66.7
    assert team0["small_sample"] is False
    assert team1["frames_used"] == 30
    assert team1["frames_excluded_too_few_visible"] == 0
    assert team1["avg_visible_players"] == 5.0
    assert team1["median_core_x_spread_m"] == 20.0
    assert team1["mean_core_x_spread_m"] == 20.0
    assert team1["min_core_x_spread_m"] == 10.0
    assert team1["max_core_x_spread_m"] == 30.0
    assert team1["median_core_y_spread_m"] == 20.0
    assert team1["mean_core_y_spread_m"] == 20.0
    assert team1["median_q1_x_m"] == 60.0
    assert team1["median_q3_x_m"] == 80.0
    assert team1["stretched_core_frames"] == 20
    assert team1["stretched_core_share_pct"] == 66.7
    assert team1["small_sample"] is False
    assert "not a bound" in out["note"]
    assert "camera crop" in out["note"]
    assert "not total depth" in out["note"]
    assert "Exactly 20" in out["note"]
    assert "small sample" in out["note"]


def test_visible_core_spread_edges():
    from app import visible_core_spread, demo_result

    def players(team, points):
        return [{"team": team, "pos": list(point)}
                for point in points]

    # Six visible players exercise the interpolation.
    # Team 0 x sorted is 0,10,20,30,40,100. The first
    # quartile rank is 0.25 * 5 = 1.25, so it is
    # 10 + 0.25 * 10 = 12.5. The third quartile rank is
    # 0.75 * 5 = 3.75, so it is 30 + 0.75 * 10 = 37.5.
    # Core x is 37.5 - 12.5 = 25, and the extreme x 100
    # does not set it. Team 0 y sorted is
    # 0,0,10,10,20,20, so the quartiles are
    # 0 + 0.25 * 10 = 2.5 and 10 + 0.75 * 10 = 17.5,
    # and core y is 17.5 - 2.5 = 15. Team 1
    # has only four visible players, so it is excluded
    # for that team only and no spread is invented,
    # while team 0 still counts in the same frame.
    edge = visible_core_spread([{
        "t": 0.0,
        "players": players(
            0, [(0, 0), (10, 0), (20, 10), (30, 10),
                (40, 20), (100, 20)])
        + players(1, [(60, 20), (80, 20), (80, 30),
                      (60, 30)])}])
    assert edge["teams"][0]["frames_used"] == 1
    assert edge["teams"][0]["avg_visible_players"] == 6.0
    assert edge["teams"][0][
        "median_core_x_spread_m"] == 25.0
    assert edge["teams"][0][
        "median_core_y_spread_m"] == 15.0
    assert edge["teams"][0]["median_q1_x_m"] == 12.5
    assert edge["teams"][0]["median_q3_x_m"] == 37.5
    assert edge["teams"][0][
        "stretched_core_share_pct"] == 100.0
    assert edge["teams"][0]["small_sample"] is True
    assert edge["teams"][1]["frames_used"] == 0
    assert edge["teams"][1][
        "frames_excluded_too_few_visible"] == 1
    assert edge["teams"][1]["avg_visible_players"] is None
    assert edge["teams"][1][
        "median_core_x_spread_m"] is None
    assert edge["teams"][1][
        "mean_core_x_spread_m"] is None
    assert edge["teams"][1][
        "median_core_y_spread_m"] is None
    assert edge["teams"][1]["median_q1_x_m"] is None
    assert edge["teams"][1]["median_q3_x_m"] is None
    assert edge["teams"][1]["stretched_core_frames"] == 0
    assert edge["teams"][1][
        "stretched_core_share_pct"] is None
    assert edge["teams"][1]["small_sample"] is True
    # Exactly five visible players at one point counts
    # and gives an honest zero core spread, with both
    # quartiles at that point and no stretched frame.
    flat = visible_core_spread([{
        "t": 0.0,
        "players": players(0, [(30, 34)] * 5)
        + players(1, [(70, 34)] * 5)}])
    for team, qx in zip(flat["teams"], (30.0, 70.0)):
        assert team["frames_used"] == 1
        assert team["median_core_x_spread_m"] == 0.0
        assert team["median_core_y_spread_m"] == 0.0
        assert team["median_q1_x_m"] == qx
        assert team["median_q3_x_m"] == qx
        assert team["stretched_core_share_pct"] == 0.0
    # Exclusions are counted by cause, never guessed.
    # Two untimed frames, four bad player entries (nan
    # position, None position, a bool coordinate, and a
    # non dict entry), and two unknown team players.
    # Each team is too few in one of the two timed
    # frames and counts in the other, where all five
    # visible players share one point, so core spread
    # is 0.
    messy = visible_core_spread([
        {"players": players(0, [(10, 34)] * 5)
         + players(1, [(90, 34)] * 5)},
        {"t": float("nan"),
         "players": players(0, [(10, 34)] * 5)
         + players(1, [(90, 34)] * 5)},
        {"t": 0.0,
         "players": players(0, [(10, 34)] * 5)
         + players(1, [(90, 34)] * 4) + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 1, "pos": None},
            {"team": 0, "pos": [True, 34]},
            "not a player",
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
        {"t": 1.0,
         "players": players(0, [(10, 34)] * 4)
         + players(1, [(90, 34)] * 5)},
    ])
    assert messy["frames_total"] == 4
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 4
    assert messy["unknown_team_excluded"] == 2
    for team in messy["teams"]:
        assert team["frames_used"] == 1
        assert team["frames_excluded_too_few_visible"] == 1
        assert team["median_core_x_spread_m"] == 0.0
        assert team["stretched_core_share_pct"] == 0.0
    # No frames invents no core spread number.
    for empty in (visible_core_spread([]),
                  visible_core_spread(None)):
        assert empty["frames_total"] == 0
        for team in empty["teams"]:
            assert team["frames_used"] == 0
            assert team["avg_visible_players"] is None
            assert team["median_core_x_spread_m"] is None
            assert team["mean_core_x_spread_m"] is None
            assert team["median_core_y_spread_m"] is None
            assert team["stretched_core_frames"] == 0
            assert team["stretched_core_share_pct"] is None
            assert team["small_sample"] is True
    # The demo result carries the new stat end to end.
    # The demo has all 11 players per team in all 151
    # frames with mirrored shapes. The home shape x
    # values sort to 5,16,16,18,18,29,32,32,45,45,48,
    # so by hand the quartiles sit near 17 and 38.5 and
    # core x near 21.5, and the y values sort to
    # 10,12,20,26,34,34,34,42,48,56,58, so the
    # quartiles are 23 and 45 and core y is 22 before
    # the demo ball shift and noise. That is a scale
    # check on the maths, not a realistic shape example.
    demo = demo_result()
    assert demo["version"] == 57
    assert "visible_core_spread" in demo
    demo_core = demo["visible_core_spread"]
    assert demo_core["frames_total"] == 151
    demo0, demo1 = demo_core["teams"]
    for team in (demo0, demo1):
        assert team["frames_used"] == 151
        assert team["avg_visible_players"] == 11.0
        assert team["median_core_y_spread_m"] == 22.0
        assert team["stretched_core_frames"] == 151
        assert team["stretched_core_share_pct"] == 100.0
        assert team["small_sample"] is False
    assert demo0["median_core_x_spread_m"] == 21.5
    assert demo0["mean_core_x_spread_m"] == 21.5
    assert demo0["min_core_x_spread_m"] == 20.6
    assert demo0["max_core_x_spread_m"] == 22.2
    assert demo0["median_q1_x_m"] == 17.7
    assert demo0["median_q3_x_m"] == 39.3
    assert demo1["median_core_x_spread_m"] == 21.4
    assert demo1["mean_core_x_spread_m"] == 21.5
    assert demo1["min_core_x_spread_m"] == 20.6
    assert demo1["max_core_x_spread_m"] == 22.1
    assert demo1["median_q1_x_m"] == 67.3
    assert demo1["median_q3_x_m"] == 88.7


def test_visible_pairwise_spacing_synthetic():
    from app import visible_pairwise_spacing, VERSION
    assert VERSION == 57
    # Synthetic only. Five visible players per team in
    # every one of 30 frames, all on the line y = 34, so
    # each pair distance is the absolute x difference and
    # there are 5 * 4 / 2 = 10 pairs per team per frame.
    # For five equally spaced players with spacing s the
    # pair distances are s four times, 2s three times,
    # 3s twice, and 4s once, summing to 20s, so the frame
    # mean pair distance is 20s / 10 = 2s and the frame
    # median pair distance, the average of the 5th and
    # 6th sorted distances, both 2s, is also 2s.
    # Team 0 spacing is 10, 5, and 15 metres for ten
    # frames each, so frame mean pair distances are 20
    # (exactly on the wide boundary), 10, and 30. The
    # median is 20, the mean is 600 / 30 = 20, smallest
    # 10, largest 30, and exactly 20 counts as wide, so
    # 20 of 30 frames, 66.7 percent, are wide. Frame
    # median pair distances match the frame means here,
    # so their median and mean are also 20 and 20.
    # Team 1 spacing is 5 for 15 frames, 10 for 10
    # frames, and 15 for 5 frames, so frame mean pair
    # distances are 10 fifteen times, 20 ten times, and
    # 30 five times. The median is the average of the
    # 15th and 16th sorted values, (10 + 20) / 2 = 15,
    # the mean is (150 + 200 + 150) / 30 = 16.7 rounded,
    # smallest 10, largest 30, and 15 of 30 frames,
    # 50.0 percent, are wide.
    def players(team, start, spacing):
        return [{"team": team,
                 "pos": [start + spacing * i, 34]}
                for i in range(5)]

    team0_spacings = [10] * 10 + [5] * 10 + [15] * 10
    team1_spacings = [5] * 15 + [10] * 10 + [15] * 5
    frames = []
    for spacing0, spacing1 in zip(team0_spacings,
                                  team1_spacings):
        frames.append({
            "t": float(len(frames)),
            "players": players(0, 0, spacing0)
            + players(1, 20, spacing1)})
    out = visible_pairwise_spacing(frames)
    assert out["frames_total"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["min_visible_players"] == 5
    assert out["wide_spacing_m"] == 20.0
    team0, team1 = out["teams"]
    assert team0["frames_used"] == 30
    assert team0["frames_excluded_too_few_visible"] == 0
    assert team0["avg_visible_players"] == 5.0
    assert team0["avg_pairs_per_frame"] == 10.0
    assert team0["median_mean_pair_distance_m"] == 20.0
    assert team0["mean_mean_pair_distance_m"] == 20.0
    assert team0["min_mean_pair_distance_m"] == 10.0
    assert team0["max_mean_pair_distance_m"] == 30.0
    assert team0["median_median_pair_distance_m"] == 20.0
    assert team0["mean_median_pair_distance_m"] == 20.0
    assert team0["wide_frames"] == 20
    assert team0["wide_share_pct"] == 66.7
    assert team0["small_sample"] is False
    assert team1["frames_used"] == 30
    assert team1["frames_excluded_too_few_visible"] == 0
    assert team1["avg_visible_players"] == 5.0
    assert team1["avg_pairs_per_frame"] == 10.0
    assert team1["median_mean_pair_distance_m"] == 15.0
    assert team1["mean_mean_pair_distance_m"] == 16.7
    assert team1["min_mean_pair_distance_m"] == 10.0
    assert team1["max_mean_pair_distance_m"] == 30.0
    assert team1["median_median_pair_distance_m"] == 15.0
    assert team1["mean_median_pair_distance_m"] == 16.7
    assert team1["wide_frames"] == 15
    assert team1["wide_share_pct"] == 50.0
    assert team1["small_sample"] is False
    assert "not a bound" in out["note"]
    assert "camera crop" in out["note"]
    assert "not shape quality" in out["note"]
    assert "Exactly 20" in out["note"]
    assert "small sample" in out["note"]


def test_visible_pairwise_spacing_edges():
    from app import visible_pairwise_spacing, demo_result

    def players(team, points):
        return [{"team": team, "pos": list(point)}
                for point in points]

    # Six visible players on a line at x 0 to 50 in
    # 10 metre steps give 6 * 5 / 2 = 15 pairs. Pair
    # distances are 10 five times, 20 four times, 30
    # three times, 40 twice, and 50 once, summing to
    # 50 + 80 + 90 + 80 + 50 = 350, so the frame mean
    # is 350 / 15 = 23.3 rounded and the frame median,
    # the 8th of 15 sorted distances, is 20. Team 1 has
    # only four visible players, so it is excluded for
    # that team only and no spacing is invented, while
    # team 0 still counts in the same frame.
    edge = visible_pairwise_spacing([{
        "t": 0.0,
        "players": players(
            0, [(10 * i, 34) for i in range(6)])
        + players(1, [(60, 20), (80, 20), (80, 30),
                      (60, 30)])}])
    assert edge["teams"][0]["frames_used"] == 1
    assert edge["teams"][0]["avg_visible_players"] == 6.0
    assert edge["teams"][0]["avg_pairs_per_frame"] == 15.0
    assert edge["teams"][0][
        "median_mean_pair_distance_m"] == 23.3
    assert edge["teams"][0][
        "median_median_pair_distance_m"] == 20.0
    assert edge["teams"][0]["wide_share_pct"] == 100.0
    assert edge["teams"][0]["small_sample"] is True
    assert edge["teams"][1]["frames_used"] == 0
    assert edge["teams"][1][
        "frames_excluded_too_few_visible"] == 1
    assert edge["teams"][1]["avg_visible_players"] is None
    assert edge["teams"][1]["avg_pairs_per_frame"] is None
    assert edge["teams"][1][
        "median_mean_pair_distance_m"] is None
    assert edge["teams"][1][
        "mean_mean_pair_distance_m"] is None
    assert edge["teams"][1][
        "median_median_pair_distance_m"] is None
    assert edge["teams"][1]["wide_frames"] == 0
    assert edge["teams"][1]["wide_share_pct"] is None
    assert edge["teams"][1]["small_sample"] is True
    # Exactly five visible players at one point counts
    # and gives an honest zero pair distance, with no
    # wide frame.
    flat = visible_pairwise_spacing([{
        "t": 0.0,
        "players": players(0, [(30, 34)] * 5)
        + players(1, [(70, 34)] * 5)}])
    for team in flat["teams"]:
        assert team["frames_used"] == 1
        assert team["avg_pairs_per_frame"] == 10.0
        assert team["median_mean_pair_distance_m"] == 0.0
        assert team["median_median_pair_distance_m"] == 0.0
        assert team["wide_share_pct"] == 0.0
    # Exclusions are counted by cause, never guessed.
    # Two untimed frames, four bad player entries (nan
    # position, None position, a bool coordinate, and a
    # non dict entry), and two unknown team players.
    # Each team is too few in one of the two timed
    # frames and counts in the other, where all five
    # visible players share one point, so pair distance
    # is 0.
    messy = visible_pairwise_spacing([
        {"players": players(0, [(10, 34)] * 5)
         + players(1, [(90, 34)] * 5)},
        {"t": float("nan"),
         "players": players(0, [(10, 34)] * 5)
         + players(1, [(90, 34)] * 5)},
        {"t": 0.0,
         "players": players(0, [(10, 34)] * 5)
         + players(1, [(90, 34)] * 4) + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 1, "pos": None},
            {"team": 0, "pos": [True, 34]},
            "not a player",
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
        {"t": 1.0,
         "players": players(0, [(10, 34)] * 4)
         + players(1, [(90, 34)] * 5)},
    ])
    assert messy["frames_total"] == 4
    assert messy["unusable_frames_excluded"] == 2
    assert messy["invalid_position_excluded"] == 4
    assert messy["unknown_team_excluded"] == 2
    for team in messy["teams"]:
        assert team["frames_used"] == 1
        assert team["frames_excluded_too_few_visible"] == 1
        assert team["median_mean_pair_distance_m"] == 0.0
        assert team["wide_share_pct"] == 0.0
    # No frames invents no spacing number.
    for empty in (visible_pairwise_spacing([]),
                  visible_pairwise_spacing(None)):
        assert empty["frames_total"] == 0
        for team in empty["teams"]:
            assert team["frames_used"] == 0
            assert team["avg_visible_players"] is None
            assert team["avg_pairs_per_frame"] is None
            assert team[
                "median_mean_pair_distance_m"] is None
            assert team[
                "mean_mean_pair_distance_m"] is None
            assert team[
                "median_median_pair_distance_m"] is None
            assert team["wide_frames"] == 0
            assert team["wide_share_pct"] is None
            assert team["small_sample"] is True
    # The demo result carries the new stat end to end.
    # The demo has all 11 players per team in all 151
    # frames with mirrored shapes, so 55 pairs per team
    # per frame. The home shape spans about 43 metres
    # in x and 48 metres in y, so a mean pair distance
    # near 28.5 metres is the right scale. That is a
    # scale check on the maths, not a realistic shape
    # example.
    demo = demo_result()
    assert demo["version"] == 57
    assert "visible_pairwise_spacing" in demo
    demo_pairwise = demo["visible_pairwise_spacing"]
    assert demo_pairwise["frames_total"] == 151
    demo0, demo1 = demo_pairwise["teams"]
    for team in (demo0, demo1):
        assert team["frames_used"] == 151
        assert team["avg_visible_players"] == 11.0
        assert team["avg_pairs_per_frame"] == 55.0
        assert team["median_mean_pair_distance_m"] == 28.5
        assert team["mean_mean_pair_distance_m"] == 28.5
        assert team["median_median_pair_distance_m"] == 27.3
        assert team["wide_frames"] == 151
        assert team["wide_share_pct"] == 100.0
        assert team["small_sample"] is False
    assert demo0["min_mean_pair_distance_m"] == 28.2
    assert demo0["max_mean_pair_distance_m"] == 28.9
    assert demo1["min_mean_pair_distance_m"] == 28.2
    assert demo1["max_mean_pair_distance_m"] == 28.8


def test_visible_ball_proximity_synthetic():
    from app import visible_ball_proximity, VERSION
    assert VERSION == 57
    # Synthetic only. Nearest opponent distance already
    # exists as opponent pressure (v33), so v43 measures
    # the nearest visible player to the ball instead.
    # The ball sits at (50, 34) in all 30 frames. Each
    # team has five visible players: one nearest player
    # on the line y = 34 at a set distance from the ball
    # and four far players over 40 m from the ball, so
    # the nearest distance is the set distance by hand.
    # Frames 1 to 10: team 0 nearest 1 m, team 1 nearest
    # 3 m, so team 0 is closest with margin 3 - 1 = +2.
    # Frames 11 to 20: both nearest exactly 2 m, so the
    # frame is tied, the margin is 0, and exactly 2
    # counts as close for both teams. Frames 21 to 30:
    # team 0 nearest 6 m, team 1 nearest 5 m, so team 1
    # is closest and team 0 margin is 5 - 6 = -1.
    # Team 0 nearest values are 1, 2, and 6 ten times
    # each: median 2, mean 90 / 30 = 3, smallest 1,
    # largest 6, close in 20 of 30 frames, 66.7 percent.
    # Team 1 nearest values are 3, 2, and 5 ten times
    # each: median 3, mean 100 / 30 = 3.3 rounded,
    # smallest 2, largest 5, close in 10 of 30 frames,
    # 33.3 percent. Each team is strictly closest in 10
    # frames, 33.3 percent, and 10 frames, 33.3 percent,
    # are tied. Team 0 margins are +2, 0, and -1 ten
    # times each: median 0, mean 10 / 30 = 0.3 rounded.
    # Team 1 margins are the negatives: median 0, mean
    # -0.3 rounded.
    far0 = [(10, 10), (10, 58), (20, 10), (20, 58)]
    far1 = [(90, 10), (90, 58), (85, 10), (85, 58)]

    def players(team, nearest_x, far):
        return ([{"team": team, "pos": [nearest_x, 34]}]
                + [{"team": team, "pos": list(point)}
                   for point in far])

    pairs = [(49, 53)] * 10 + [(48, 52)] * 10 \
        + [(44, 55)] * 10
    frames = []
    for x0, x1 in pairs:
        frames.append({
            "t": float(len(frames)),
            "ball": [50, 34],
            "players": players(0, x0, far0)
            + players(1, x1, far1)})
    out = visible_ball_proximity(frames)
    assert out["frames_total"] == 30
    assert out["frames_used"] == 30
    assert out["unusable_frames_excluded"] == 0
    assert out["frames_excluded_no_ball"] == 0
    assert out["frames_excluded_bad_ball"] == 0
    assert out["frames_excluded_too_few_visible"] == 0
    assert out["invalid_position_excluded"] == 0
    assert out["unknown_team_excluded"] == 0
    assert out["min_visible_players"] == 5
    assert out["close_m"] == 2.0
    assert out["tied_frames"] == 10
    assert out["tied_share_pct"] == 33.3
    team0, team1 = out["teams"]
    assert team0["frames_used"] == 30
    assert team0["avg_visible_players"] == 5.0
    assert team0["median_nearest_ball_m"] == 2.0
    assert team0["mean_nearest_ball_m"] == 3.0
    assert team0["min_nearest_ball_m"] == 1.0
    assert team0["max_nearest_ball_m"] == 6.0
    assert team0["close_frames"] == 20
    assert team0["close_share_pct"] == 66.7
    assert team0["closest_frames"] == 10
    assert team0["closest_share_pct"] == 33.3
    assert team0["tied_frames"] == 10
    assert team0["tied_share_pct"] == 33.3
    assert team0["median_margin_m"] == 0.0
    assert team0["mean_margin_m"] == 0.3
    assert team0["small_sample"] is False
    assert team1["frames_used"] == 30
    assert team1["avg_visible_players"] == 5.0
    assert team1["median_nearest_ball_m"] == 3.0
    assert team1["mean_nearest_ball_m"] == 3.3
    assert team1["min_nearest_ball_m"] == 2.0
    assert team1["max_nearest_ball_m"] == 5.0
    assert team1["close_frames"] == 10
    assert team1["close_share_pct"] == 33.3
    assert team1["closest_frames"] == 10
    assert team1["closest_share_pct"] == 33.3
    assert team1["tied_frames"] == 10
    assert team1["tied_share_pct"] == 33.3
    assert team1["median_margin_m"] == 0.0
    assert team1["mean_margin_m"] == -0.3
    assert team1["small_sample"] is False
    assert "upper bound" in out["note"]
    assert "Exactly 2" in out["note"]
    assert "not possession" in out["note"]
    assert "small sample" in out["note"]


def test_visible_ball_proximity_edges():
    from app import visible_ball_proximity, demo_result

    def players(team, points):
        return [{"team": team, "pos": list(point)}
                for point in points]

    far0 = [(10, 10), (10, 58), (20, 10), (20, 58)]
    far1 = [(90, 10), (90, 58), (85, 10), (85, 58)]
    # One frame, ball at (50, 34). Team 0 has six
    # visible players with the nearest on the ball, so
    # nearest distance 0 and close. Team 1 nearest is
    # exactly 2 m away, which counts as close on the
    # inclusive boundary. Team 0 is strictly closest
    # with margin 2 - 0 = +2, team 1 margin -2, and no
    # tie. One used frame is a small sample.
    edge = visible_ball_proximity([{
        "t": 0.0,
        "ball": [50, 34],
        "players": players(0, [(50, 34), (30, 34)] + far0)
        + players(1, [(52, 34)] + far1)}])
    assert edge["frames_used"] == 1
    assert edge["tied_frames"] == 0
    assert edge["teams"][0]["avg_visible_players"] == 6.0
    assert edge["teams"][0]["median_nearest_ball_m"] == 0.0
    assert edge["teams"][0]["close_share_pct"] == 100.0
    assert edge["teams"][0]["closest_share_pct"] == 100.0
    assert edge["teams"][0]["median_margin_m"] == 2.0
    assert edge["teams"][0]["small_sample"] is True
    assert edge["teams"][1]["avg_visible_players"] == 5.0
    assert edge["teams"][1]["median_nearest_ball_m"] == 2.0
    assert edge["teams"][1]["close_share_pct"] == 100.0
    assert edge["teams"][1]["closest_frames"] == 0
    assert edge["teams"][1]["closest_share_pct"] == 0.0
    assert edge["teams"][1]["median_margin_m"] == -2.0
    # A frame where either team is under five visible
    # players is excluded for both teams, the stricter
    # v36 rule, and no proximity number is invented.
    thin = visible_ball_proximity([{
        "t": 0.0,
        "ball": [50, 34],
        "players": players(0, [(49, 34)] + far0)
        + players(1, [(51, 34)] + far1[:3])}])
    assert thin["frames_used"] == 0
    assert thin["frames_excluded_too_few_visible"] == 1
    for team in thin["teams"]:
        assert team["frames_used"] == 0
        assert team["avg_visible_players"] is None
        assert team["median_nearest_ball_m"] is None
        assert team["mean_nearest_ball_m"] is None
        assert team["close_frames"] == 0
        assert team["close_share_pct"] is None
        assert team["closest_frames"] == 0
        assert team["closest_share_pct"] is None
        assert team["median_margin_m"] is None
        assert team["small_sample"] is True
    # Exclusions are counted by cause, never guessed.
    # Two untimed frames, one frame with no ball, two
    # frames with an unusable ball (nan coordinate and a
    # string), then one counted frame carrying four bad
    # player entries (nan position, None position, a
    # bool coordinate, and a non dict entry) and two
    # unknown team players beside five good visible
    # players per team. In the counted frame team 0
    # nearest is 1 m and team 1 nearest is 1 m, a tie.
    good = players(0, [(49, 34)] + far0) \
        + players(1, [(51, 34)] + far1)
    messy = visible_ball_proximity([
        {"ball": [50, 34], "players": good},
        {"t": float("nan"), "ball": [50, 34],
         "players": good},
        {"t": 0.0, "ball": None, "players": good},
        {"t": 1.0, "ball": [float("nan"), 34],
         "players": good},
        {"t": 2.0, "ball": "ball", "players": good},
        {"t": 3.0, "ball": [50, 34], "players": good + [
            {"team": 0, "pos": [float("nan"), 34]},
            {"team": 1, "pos": None},
            {"team": 0, "pos": [True, 34]},
            "not a player",
            {"team": None, "pos": [50, 34]},
            {"team": 7, "pos": [50, 34]}]},
    ])
    assert messy["frames_total"] == 6
    assert messy["frames_used"] == 1
    assert messy["unusable_frames_excluded"] == 2
    assert messy["frames_excluded_no_ball"] == 1
    assert messy["frames_excluded_bad_ball"] == 2
    assert messy["frames_excluded_too_few_visible"] == 0
    assert messy["invalid_position_excluded"] == 4
    assert messy["unknown_team_excluded"] == 2
    assert messy["tied_frames"] == 1
    assert messy["tied_share_pct"] == 100.0
    for team in messy["teams"]:
        assert team["median_nearest_ball_m"] == 1.0
        assert team["closest_frames"] == 0
        assert team["median_margin_m"] == 0.0
    # No frames invents no proximity number.
    for empty in (visible_ball_proximity([]),
                  visible_ball_proximity(None)):
        assert empty["frames_total"] == 0
        assert empty["frames_used"] == 0
        assert empty["tied_share_pct"] is None
        for team in empty["teams"]:
            assert team["frames_used"] == 0
            assert team["median_nearest_ball_m"] is None
            assert team["close_share_pct"] is None
            assert team["closest_share_pct"] is None
            assert team["median_margin_m"] is None
            assert team["small_sample"] is True
    # The demo result carries the new stat end to end.
    # The demo has all 11 players per team and a usable
    # ball in all 151 frames, so every frame counts.
    # The demo ball swings around the centre while both
    # shapes sit in their own halves, so a median
    # nearest distance near 10 m and no close frames is
    # the right scale, and the closest shares plus the
    # tied share sum to 100 percent. Team 1 smallest
    # nearest rounds to 2.0 m but stays above 2 before
    # rounding, so it is not a close frame. That is a
    # scale check on the maths, not a realistic contest
    # example.
    demo = demo_result()
    assert demo["version"] == 57
    assert "visible_ball_proximity" in demo
    demo_proximity = demo["visible_ball_proximity"]
    assert demo_proximity["frames_total"] == 151
    assert demo_proximity["frames_used"] == 151
    assert demo_proximity["tied_frames"] == 0
    demo0, demo1 = demo_proximity["teams"]
    for team in (demo0, demo1):
        assert team["frames_used"] == 151
        assert team["avg_visible_players"] == 11.0
        assert team["close_frames"] == 0
        assert team["close_share_pct"] == 0.0
        assert team["small_sample"] is False
    assert demo0["median_nearest_ball_m"] == 11.4
    assert demo0["mean_nearest_ball_m"] == 13.2
    assert demo0["min_nearest_ball_m"] == 3.6
    assert demo0["max_nearest_ball_m"] == 24.7
    assert demo0["closest_frames"] == 64
    assert demo0["closest_share_pct"] == 42.4
    assert demo0["median_margin_m"] == -3.9
    assert demo0["mean_margin_m"] == -1.2
    assert demo1["median_nearest_ball_m"] == 9.5
    assert demo1["mean_nearest_ball_m"] == 12.0
    assert demo1["min_nearest_ball_m"] == 2.0
    assert demo1["max_nearest_ball_m"] == 25.5
    assert demo1["closest_frames"] == 87
    assert demo1["closest_share_pct"] == 57.6
    assert demo1["median_margin_m"] == 3.9
    assert demo1["mean_margin_m"] == 1.2


def test_ball_track_audit_synthetic():
    from app import ball_track_audit, VERSION
    assert VERSION == 57
    # Synthetic only. Possession, ball side overload
    # (v36), visible ball proximity (v43), and detected
    # passes all trust the stored ball position, but
    # nothing reported how often a usable ball position
    # exists or whether consecutive positions imply a
    # plausible speed, so v44 audits the ball track
    # itself. Hand check: 31 usable ball samples every
    # 0.5 s from t = 0 to t = 15 along y = 34, starting
    # at x = 10. The first 20 steps move 2 m each, so
    # 2 / 0.5 = 4 m/s and x reaches 50. The next 9 steps
    # move 10 m each, alternating direction, so
    # 10 / 0.5 = 20 m/s and x ends at 60. The last step
    # moves 25 m, so 25 / 0.5 = 50 m/s, strictly above
    # the 40 m/s flag line, and x ends at 85. Speeds are
    # therefore 4 twenty times, 20 nine times, and 50
    # once over 30 pairs: median 4, mean
    # (80 + 180 + 50) / 30 = 310 / 30 = 10.3 rounded,
    # max 50, flagged 1 of 30, 3.3 percent. Ten timed
    # no ball frames follow at t = 15.5 to 20, so 31 of
    # 41 timed frames carry a ball, 75.6 percent
    # coverage, and every gap between ball samples is
    # 0.5 s, median and max 0.5, none over 1 s. Thirty
    # speed pairs is not a small sample.
    xs = [10]
    for _step in range(20):
        xs.append(xs[-1] + 2)
    for step in range(9):
        xs.append(xs[-1] + (10 if step % 2 == 0 else -10))
    xs.append(xs[-1] + 25)
    assert len(xs) == 31 and xs[-1] == 85
    frames = [{"t": i * 0.5, "ball": [x, 34],
               "players": []}
              for i, x in enumerate(xs)]
    frames += [{"t": 15.5 + i * 0.5, "ball": None,
                "players": []} for i in range(10)]
    out = ball_track_audit(frames)
    assert out["frames_total"] == 41
    assert out["timed_frames"] == 41
    assert out["unusable_frames_excluded"] == 0
    assert out["ball_frames"] == 31
    assert out["frames_no_ball"] == 10
    assert out["frames_bad_ball"] == 0
    assert out["ball_coverage_pct"] == 75.6
    assert out["first_ball_t_s"] == 0.0
    assert out["last_ball_t_s"] == 15.0
    assert out["ball_span_s"] == 15.0
    assert out["gap_pairs"] == 30
    assert out["median_gap_s"] == 0.5
    assert out["max_gap_s"] == 0.5
    assert out["gaps_over_max_pair_gap"] == 0
    assert out["speed_pairs"] == 30
    assert out["pairs_excluded_long_gap"] == 0
    assert out["pairs_excluded_nonpositive_dt"] == 0
    assert out["median_implied_speed_mps"] == 4.0
    assert out["mean_implied_speed_mps"] == 10.3
    assert out["max_implied_speed_mps"] == 50.0
    assert out["flagged_jump_pairs"] == 1
    assert out["flagged_jump_share_pct"] == 3.3
    assert out["small_sample"] is False
    assert "exactly 40 is not" in out["note"]
    assert "not proof" in out["note"]
    assert "still include flagged" in out["note"]
    assert "small sample" in out["note"]


def test_ball_track_audit_edges():
    from app import ball_track_audit, demo_result
    # Exactly 40 m/s is not flagged, only strictly
    # above 40 is. Ball (10, 34) at t = 0, (30, 34) at
    # t = 0.5 is 20 m in 0.5 s, exactly 40 m/s. Then
    # (50.1, 34) at t = 1 is 20.1 m in 0.5 s, 40.2 m/s,
    # flagged. Two pairs give median and mean
    # (40 + 40.2) / 2 = 40.1, max 40.2, flagged 1 of 2,
    # 50 percent, and two pairs is a small sample.
    edge = ball_track_audit([
        {"t": 0.0, "ball": [10, 34], "players": []},
        {"t": 0.5, "ball": [30, 34], "players": []},
        {"t": 1.0, "ball": [50.1, 34], "players": []}])
    assert edge["ball_coverage_pct"] == 100.0
    assert edge["speed_pairs"] == 2
    assert edge["median_implied_speed_mps"] == 40.1
    assert edge["mean_implied_speed_mps"] == 40.1
    assert edge["max_implied_speed_mps"] == 40.2
    assert edge["flagged_jump_pairs"] == 1
    assert edge["flagged_jump_share_pct"] == 50.0
    assert edge["small_sample"] is True
    # A ball lost for over 1 s gets no implied speed,
    # however far it reappears, because it can travel,
    # stop, and restart across a long loss. Ball at
    # t = 0, no ball at t = 0.5, ball 60 m away at
    # t = 2.5: coverage 2 of 3 timed frames, 66.7
    # percent, one gap pair of 2.5 s counted over the
    # 1 s limit, zero speed pairs, and no speed or
    # flagged share invented.
    lost = ball_track_audit([
        {"t": 0.0, "ball": [10, 34], "players": []},
        {"t": 0.5, "ball": None, "players": []},
        {"t": 2.5, "ball": [70, 34], "players": []}])
    assert lost["ball_frames"] == 2
    assert lost["frames_no_ball"] == 1
    assert lost["ball_coverage_pct"] == 66.7
    assert lost["gap_pairs"] == 1
    assert lost["median_gap_s"] == 2.5
    assert lost["max_gap_s"] == 2.5
    assert lost["gaps_over_max_pair_gap"] == 1
    assert lost["speed_pairs"] == 0
    assert lost["pairs_excluded_long_gap"] == 1
    assert lost["median_implied_speed_mps"] is None
    assert lost["mean_implied_speed_mps"] is None
    assert lost["max_implied_speed_mps"] is None
    assert lost["flagged_jump_pairs"] == 0
    assert lost["flagged_jump_share_pct"] is None
    # Exclusions are counted by cause, never guessed.
    # Three unusable frames (missing t, nan t, and a
    # non dict entry), then four timed frames: one no
    # ball, two bad ball positions (nan coordinate and
    # a bool coordinate), and one good ball. Coverage
    # is 1 of 4 timed frames, 25 percent, with no pair
    # and no gap or speed invented.
    messy = ball_track_audit([
        {"ball": [50, 34], "players": []},
        {"t": float("nan"), "ball": [50, 34],
         "players": []},
        "not a frame",
        {"t": 0.0, "ball": None, "players": []},
        {"t": 0.5, "ball": [float("nan"), 34],
         "players": []},
        {"t": 1.0, "ball": [True, 34], "players": []},
        {"t": 1.5, "ball": [50, 34], "players": []}])
    assert messy["frames_total"] == 7
    assert messy["timed_frames"] == 4
    assert messy["unusable_frames_excluded"] == 3
    assert messy["ball_frames"] == 1
    assert messy["frames_no_ball"] == 1
    assert messy["frames_bad_ball"] == 2
    assert messy["ball_coverage_pct"] == 25.0
    assert messy["first_ball_t_s"] == 1.5
    assert messy["last_ball_t_s"] == 1.5
    assert messy["ball_span_s"] == 0.0
    assert messy["gap_pairs"] == 0
    assert messy["median_gap_s"] is None
    assert messy["max_gap_s"] is None
    assert messy["speed_pairs"] == 0
    assert messy["median_implied_speed_mps"] is None
    # Duplicate and backwards timestamps get no speed
    # and no gap: t = 1, t = 1 again, then t = 0.5,
    # all with a ball, so coverage is 100 percent but
    # both pairs are excluded as nonpositive steps.
    backwards = ball_track_audit([
        {"t": 1.0, "ball": [10, 34], "players": []},
        {"t": 1.0, "ball": [20, 34], "players": []},
        {"t": 0.5, "ball": [30, 34], "players": []}])
    assert backwards["ball_coverage_pct"] == 100.0
    assert backwards["gap_pairs"] == 0
    assert backwards["speed_pairs"] == 0
    assert backwards["pairs_excluded_nonpositive_dt"] == 2
    assert backwards["median_implied_speed_mps"] is None
    # No frames invents no audit number.
    for empty in (ball_track_audit([]),
                  ball_track_audit(None)):
        assert empty["frames_total"] == 0
        assert empty["timed_frames"] == 0
        assert empty["ball_frames"] == 0
        assert empty["ball_coverage_pct"] is None
        assert empty["first_ball_t_s"] is None
        assert empty["median_gap_s"] is None
        assert empty["speed_pairs"] == 0
        assert empty["median_implied_speed_mps"] is None
        assert empty["flagged_jump_share_pct"] is None
        assert empty["small_sample"] is True
    # The demo result carries the audit end to end. The
    # demo stores a usable ball in all 151 frames every
    # 0.2 s, so coverage is 100 percent, 150 gap and
    # speed pairs, and the swinging demo ball implies a
    # median 5.5 m/s, mean 5.0 m/s, max 7.3 m/s, with
    # nothing flagged. That is a scale check on the
    # maths, not a detection quality claim.
    demo = demo_result()
    assert demo["version"] == 57
    assert "ball_track_audit" in demo
    audit = demo["ball_track_audit"]
    assert audit["frames_total"] == 151
    assert audit["timed_frames"] == 151
    assert audit["ball_frames"] == 151
    assert audit["frames_no_ball"] == 0
    assert audit["frames_bad_ball"] == 0
    assert audit["ball_coverage_pct"] == 100.0
    assert audit["ball_span_s"] == 30.0
    assert audit["gap_pairs"] == 150
    assert audit["median_gap_s"] == 0.2
    assert audit["max_gap_s"] == 0.2
    assert audit["speed_pairs"] == 150
    assert audit["median_implied_speed_mps"] == 5.5
    assert audit["mean_implied_speed_mps"] == 5.0
    assert audit["max_implied_speed_mps"] == 7.3
    assert audit["flagged_jump_pairs"] == 0
    assert audit["flagged_jump_share_pct"] == 0.0
    assert audit["small_sample"] is False


def test_player_track_audit_synthetic():
    from app import player_track_audit, VERSION
    assert VERSION == 57
    # Synthetic only. Every player stat trusts stored
    # track ids, but nothing reported whether a track
    # stays present through its own span or keeps
    # dropping out. Hand check over 41 timed frames,
    # t = i * 0.5 for i = 0 to 40. Track 1 is in all
    # 41 frames. Track 2 is in frames 0 to 20 and 25
    # to 40, so 37 appearances, 4 missing frames inside
    # its span, 2 segments, and a return gap from
    # t = 10 to t = 12.5, which is 2.5 s. Track 3 is
    # in frames 10 to 30 only, 21 appearances with no
    # missing frame inside its span, so entering late
    # and leaving early costs it nothing. Track 4 is
    # in every even frame, 21 appearances, 20 missing
    # frames, 21 segments, and 20 return gaps of 1 s.
    # Track 5 is in the last 3 frames, a short track
    # under 5 appearances. Totals: 5 distinct tracks,
    # 41 + 37 + 21 + 21 + 3 = 123 appearances and
    # entries, span slots 41 + 41 + 21 + 41 + 3 = 147,
    # missing 24, pooled within span coverage
    # 123 / 147 = 83.7 percent rounded. Per track
    # coverage is 100, 37 / 41 = 90.2, 100,
    # 21 / 41 = 51.2, and 100, so median 100 and mean
    # 88.3 rounded. Segments total 1 + 2 + 1 + 21 + 1
    # = 26, extra 21, median 1, mean 5.2, max 21, and
    # 2 of 5 tracks, 40 percent, have more than one
    # segment. Absence runs are one run of 4 plus 20
    # runs of 1, so 21 runs, median 1, max 4. Return
    # gaps are 2.5 once and 1.0 twenty times, so 21
    # gaps, median 1, max 2.5. Average visible tracks
    # is 123 / 41 = 3 per frame. Track spans are 20,
    # 20, 10, 20, and 1 s, median 20. Appearances per
    # track are 41, 37, 21, 21, and 3, median 21. One
    # of 5 tracks is short, 20 percent. Forty one
    # timed frames is not a small sample.
    frames = []
    for i in range(41):
        players = [{"track": 1, "team": 0, "pos": [10, 10]}]
        if i <= 20 or i >= 25:
            players.append({"track": 2, "team": 0,
                            "pos": [20, 10]})
        if 10 <= i <= 30:
            players.append({"track": 3, "team": 1,
                            "pos": [30, 10]})
        if i % 2 == 0:
            players.append({"track": 4, "team": 1,
                            "pos": [40, 10]})
        if i >= 38:
            players.append({"track": 5, "team": 0,
                            "pos": [50, 10]})
        frames.append({"t": i * 0.5, "players": players,
                       "ball": None})
    out = player_track_audit(frames)
    assert out["frames_total"] == 41
    assert out["timed_frames"] == 41
    assert out["unusable_frames_excluded"] == 0
    assert out["frames_bad_players"] == 0
    assert out["frames_with_players"] == 41
    assert out["player_entries"] == 123
    assert out["invalid_track_entries"] == 0
    assert out["invalid_position_entries"] == 0
    assert out["unknown_team_entries"] == 0
    assert out["distinct_tracks"] == 5
    assert out["appearances"] == 123
    assert out["duplicate_track_entries"] == 0
    assert out["frames_with_duplicate_track"] == 0
    assert out["avg_visible_tracks_per_frame"] == 3.0
    assert out["median_visible_tracks_per_frame"] == 3
    assert out["total_segments"] == 26
    assert out["extra_segments"] == 21
    assert out["median_segments_per_track"] == 1
    assert out["mean_segments_per_track"] == 5.2
    assert out["max_segments_per_track"] == 21
    assert out["multi_segment_tracks"] == 2
    assert out["multi_segment_track_share_pct"] == 40.0
    assert out["span_frame_slots"] == 147
    assert out["missing_frames_in_span"] == 24
    assert out["within_span_coverage_pct"] == 83.7
    assert out["median_track_coverage_pct"] == 100.0
    assert out["mean_track_coverage_pct"] == 88.3
    assert out["absence_runs"] == 21
    assert out["median_absence_run_frames"] == 1
    assert out["max_absence_run_frames"] == 4
    assert out["return_gaps"] == 21
    assert out["median_return_gap_s"] == 1.0
    assert out["max_return_gap_s"] == 2.5
    assert out["return_gaps_excluded_nonpositive_dt"] == 0
    assert out["median_appearances_per_track"] == 21
    assert out["median_track_span_s"] == 20.0
    assert out["short_tracks"] == 1
    assert out["short_track_share_pct"] == 20.0
    assert out["small_sample"] is False
    assert "not distinct people" in out["note"]
    assert "can swap" in out["note"]
    assert "still include fragmented" in out["note"]
    assert "small sample" in out["note"]


def test_player_track_audit_edges():
    from app import player_track_audit, demo_result
    # A sampling hole breaks a segment even with no
    # missing sampled frame, but exactly 1 s does not.
    # Track 1 at t = 0 and t = 1 in consecutive sampled
    # frames stays one segment. Track 2 at t = 0 and
    # t = 2 in consecutive sampled frames is two
    # segments with a 2 s return gap, no missing frame,
    # and full within span coverage, because coverage
    # counts sampled frames, not elapsed time.
    hole = player_track_audit([
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 2, "team": 1, "pos": [20, 10]}]},
        {"t": 1.0, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]}]},
        {"t": 2.0, "players": [
            {"track": 2, "team": 1, "pos": [21, 10]}]}])
    assert hole["distinct_tracks"] == 2
    assert hole["total_segments"] == 3
    assert hole["multi_segment_tracks"] == 1
    assert hole["missing_frames_in_span"] == 1
    assert hole["absence_runs"] == 1
    assert hole["max_absence_run_frames"] == 1
    assert hole["return_gaps"] == 1
    assert hole["median_return_gap_s"] == 2.0
    assert hole["max_return_gap_s"] == 2.0
    assert hole["small_sample"] is True
    # Track 1 span is frames 0 to 1 with no missing
    # frame and track 2 span is frames 0 to 2 with
    # frame 1 missing, so one missing frame total and
    # slots 2 + 3 = 5, appearances 4, coverage 80
    # percent. Track 2 break above is an absence, not
    # a pure sampling hole, because a sampled frame
    # exists between its appearances. A pure hole
    # needs the track alone across the jump.
    assert hole["span_frame_slots"] == 5
    assert hole["appearances"] == 4
    assert hole["within_span_coverage_pct"] == 80.0
    pure_hole = player_track_audit([
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]}]},
        {"t": 2.0, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]}]}])
    assert pure_hole["total_segments"] == 2
    assert pure_hole["missing_frames_in_span"] == 0
    assert pure_hole["absence_runs"] == 0
    assert pure_hole["within_span_coverage_pct"] == 100.0
    assert pure_hole["return_gaps"] == 1
    assert pure_hole["median_return_gap_s"] == 2.0
    exact = player_track_audit([
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]}]},
        {"t": 1.0, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]}]}])
    assert exact["total_segments"] == 1
    assert exact["return_gaps"] == 0
    assert exact["median_return_gap_s"] is None
    # A duplicate id in one frame adds an entry but not
    # an appearance, and does not inflate the visible
    # count. One frame, track 1 twice plus track 2:
    # 3 entries, 2 appearances, 2 distinct tracks,
    # 1 duplicate entry in 1 frame, average visible 2.
    duplicate = player_track_audit([
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 1, "team": 0, "pos": [12, 10]},
            {"track": 2, "team": 1, "pos": [20, 10]}]}])
    assert duplicate["player_entries"] == 3
    assert duplicate["appearances"] == 2
    assert duplicate["distinct_tracks"] == 2
    assert duplicate["duplicate_track_entries"] == 1
    assert duplicate["frames_with_duplicate_track"] == 1
    assert duplicate["avg_visible_tracks_per_frame"] == 2.0
    assert duplicate["within_span_coverage_pct"] == 100.0
    assert duplicate["short_tracks"] == 2
    assert duplicate["short_track_share_pct"] == 100.0
    # Exclusions are counted by cause, never guessed.
    # Three unusable frames (missing t, nan t, and a
    # non dict entry), then a timed frame whose players
    # value is not a list, then one timed frame with a
    # bool track id, a missing track id, a nan position,
    # a bool coordinate, and one good entry with an
    # unknown team label, which still counts for
    # presence. So 2 timed frames, 1 bad players frame,
    # 2 invalid track entries, 2 invalid position
    # entries, 1 unknown team entry, 1 distinct track.
    messy = player_track_audit([
        {"players": []},
        {"t": float("nan"), "players": []},
        "not a frame",
        {"t": 0.0, "players": "not a list"},
        {"t": 0.5, "players": [
            {"track": True, "team": 0, "pos": [10, 10]},
            {"team": 0, "pos": [10, 10]},
            {"track": 3, "team": 0,
             "pos": [float("nan"), 10]},
            {"track": 4, "team": 1, "pos": [True, 10]},
            {"track": 5, "team": 9, "pos": [50, 10]}]}])
    assert messy["frames_total"] == 5
    assert messy["timed_frames"] == 2
    assert messy["unusable_frames_excluded"] == 3
    assert messy["frames_bad_players"] == 1
    assert messy["frames_with_players"] == 1
    assert messy["player_entries"] == 1
    assert messy["invalid_track_entries"] == 2
    assert messy["invalid_position_entries"] == 2
    assert messy["unknown_team_entries"] == 1
    assert messy["distinct_tracks"] == 1
    assert messy["appearances"] == 1
    assert messy["avg_visible_tracks_per_frame"] == 0.5
    assert messy["within_span_coverage_pct"] == 100.0
    # Backwards timestamps: the track is absent from a
    # sampled frame, so the segment still breaks, but
    # the return step is nonpositive, so it is counted
    # and gets no gap value. Track 1 at t = 2, absent
    # at t = 1.5, back at t = 1.0.
    backwards = player_track_audit([
        {"t": 2.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]}]},
        {"t": 1.5, "players": []},
        {"t": 1.0, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]}]}])
    assert backwards["total_segments"] == 2
    assert backwards["missing_frames_in_span"] == 1
    assert backwards["return_gaps"] == 0
    assert backwards["median_return_gap_s"] is None
    assert backwards[
        "return_gaps_excluded_nonpositive_dt"] == 1
    # No frames invents no audit number.
    for empty in (player_track_audit([]),
                  player_track_audit(None)):
        assert empty["frames_total"] == 0
        assert empty["timed_frames"] == 0
        assert empty["distinct_tracks"] == 0
        assert empty["appearances"] == 0
        assert empty["avg_visible_tracks_per_frame"] is None
        assert empty["total_segments"] == 0
        assert empty["median_segments_per_track"] is None
        assert empty["mean_segments_per_track"] is None
        assert empty["max_segments_per_track"] is None
        assert empty["multi_segment_track_share_pct"] is None
        assert empty["within_span_coverage_pct"] is None
        assert empty["median_return_gap_s"] is None
        assert empty["short_track_share_pct"] is None
        assert empty["small_sample"] is True
    # Timed frames with no players at all: coverage is
    # unavailable, not zero, because no track span
    # exists to cover.
    no_players = player_track_audit([
        {"t": 0.0, "players": []},
        {"t": 0.5, "players": []}])
    assert no_players["timed_frames"] == 2
    assert no_players["frames_with_players"] == 0
    assert no_players["avg_visible_tracks_per_frame"] == 0.0
    assert no_players["distinct_tracks"] == 0
    assert no_players["within_span_coverage_pct"] is None
    # The demo result carries the audit end to end. The
    # demo stores 22 tracks in all 151 frames, so
    # 22 * 151 = 3322 entries and appearances, 22
    # segments, nothing missing, coverage 100 percent,
    # no short or duplicate tracks, median span 30 s.
    # That is a scale check on the maths, not a
    # detection quality claim.
    demo = demo_result()
    assert demo["version"] == 57
    assert "player_track_audit" in demo
    audit = demo["player_track_audit"]
    assert audit["frames_total"] == 151
    assert audit["timed_frames"] == 151
    assert audit["player_entries"] == 3322
    assert audit["distinct_tracks"] == 22
    assert audit["appearances"] == 3322
    assert audit["duplicate_track_entries"] == 0
    assert audit["avg_visible_tracks_per_frame"] == 22.0
    assert audit["median_visible_tracks_per_frame"] == 22
    assert audit["total_segments"] == 22
    assert audit["extra_segments"] == 0
    assert audit["multi_segment_tracks"] == 0
    assert audit["multi_segment_track_share_pct"] == 0.0
    assert audit["span_frame_slots"] == 3322
    assert audit["missing_frames_in_span"] == 0
    assert audit["within_span_coverage_pct"] == 100.0
    assert audit["absence_runs"] == 0
    assert audit["return_gaps"] == 0
    assert audit["median_return_gap_s"] is None
    assert audit["median_appearances_per_track"] == 151
    assert audit["median_track_span_s"] == 30.0
    assert audit["short_tracks"] == 0
    assert audit["small_sample"] is False


def test_frame_sampling_audit_synthetic():
    from app import frame_sampling_audit, VERSION
    assert VERSION == 57
    # Synthetic only. Every speed and distance number
    # divides by a stored time step, but nothing checked
    # the timestamps themselves. Hand check over 35
    # positive intervals built from a stated list, so 36
    # timed frames starting at t = 0: two intervals of
    # 0.1, two of 0.18, twenty four of 0.2, two of 0.22,
    # two of 0.3, then 0.4, 0.6, and 1.0. Sorted, the
    # middle (18th of 35) interval is 0.2, so the median
    # interval is 0.2 s and typical sampled fps is
    # 1 / 0.2 = 5. The intervals sum to 0.2 + 0.36 + 4.8
    # + 0.44 + 0.6 + 0.4 + 0.6 + 1.0 = 8.4 s, so the
    # stored span is 8.4 s, the mean interval is
    # 8.4 / 35 = 0.24 s, and overall stored fps is
    # 35 / 8.4 = 4.2 rounded, pulled below the typical
    # 5 by the long gaps. Nearest rank percentiles: the
    # 10th is the 4th sorted interval, 0.18, and the
    # 90th is the 32nd, 0.3. Within 10 percent of the
    # 0.2 median means 0.18 to 0.22 inclusive, which is
    # 2 + 24 + 2 = 28 intervals, 28 / 35 = 80 percent,
    # with the boundary values 0.18 and 0.22 counted.
    # Below half the median means strictly under 0.1, so
    # the two 0.1 intervals do not count and the count
    # is 0. Long gaps are strictly over twice the
    # median, over 0.4, so 0.6 and 1.0 count but the
    # exactly 0.4 interval does not: 2 long gaps,
    # 2 / 35 = 5.7 percent rounded, longest 1.0 s,
    # long gap time 1.6 s, 1.6 / 8.4 = 19.0 percent of
    # positive step time rounded. Estimated missing
    # sampled frames: 0.6 / 0.2 = 3 intervals, minus 1
    # is 2, and 1.0 / 0.2 = 5, minus 1 is 4, total 6,
    # assuming the 0.2 cadence was meant to run through
    # both gaps. Thirty five intervals is not a small
    # sample.
    intervals = ([0.1] * 2 + [0.18] * 2 + [0.2] * 24
                 + [0.22] * 2 + [0.3] * 2
                 + [0.4, 0.6, 1.0])
    times = [0.0]
    for step in intervals:
        times.append(round(times[-1] + step, 2))
    out = frame_sampling_audit(
        [{"t": t, "players": [], "ball": None}
         for t in times])
    assert out["long_gap_multiple"] == 2.0
    assert out["jitter_tolerance_pct"] == 10.0
    assert out["frames_total"] == 36
    assert out["timed_frames"] == 36
    assert out["unusable_frames_excluded"] == 0
    assert out["first_t_s"] == 0.0
    assert out["last_t_s"] == 8.4
    assert out["min_t_s"] == 0.0
    assert out["max_t_s"] == 8.4
    assert out["stored_span_s"] == 8.4
    assert out["time_range_s"] == 8.4
    assert out["steps_total"] == 35
    assert out["positive_steps"] == 35
    assert out["duplicate_steps"] == 0
    assert out["backwards_steps"] == 0
    assert out["nonpositive_steps"] == 0
    assert out["intervals"] == 35
    assert out["median_interval_s"] == 0.2
    assert out["mean_interval_s"] == 0.24
    assert out["min_interval_s"] == 0.1
    assert out["max_interval_s"] == 1.0
    assert out["p10_interval_s"] == 0.18
    assert out["p90_interval_s"] == 0.3
    assert out["typical_sampled_fps_est"] == 5.0
    assert out["overall_stored_fps_est"] == 4.2
    assert out["intervals_within_tolerance"] == 28
    assert out["intervals_within_tolerance_share_pct"] == 80.0
    assert out["intervals_below_half_median"] == 0
    assert out["intervals_below_half_median_share_pct"] == 0.0
    assert out["long_gap_steps"] == 2
    assert out["long_gap_share_pct"] == 5.7
    assert out["longest_long_gap_s"] == 1.0
    assert out["long_gap_time_s"] == 1.6
    assert out["long_gap_time_share_pct"] == 19.0
    assert out["estimated_missing_sampled_frames"] == 6
    assert out["small_sample"] is False
    assert "cannot see" in out["note"]
    assert "dropped source frames" in out["note"]
    assert "not the source video frame rate" in out["note"]
    assert "do not prove positions" in out["note"]
    assert "small sample" in out["note"]


def test_frame_sampling_audit_edges():
    from app import frame_sampling_audit
    # Exclusions are counted, never guessed, and bad
    # steps are separated by kind. Five unusable frames
    # (missing t, nan t, a non dict entry, a bool t, and
    # a string t), then usable timestamps in stored
    # order 2.0, 2.0, 1.5, 1.7, 2.7. Steps are 0, -0.5,
    # 0.2, and 1.0, so 1 duplicate step, 1 backwards
    # step, 2 nonpositive, and 2 positive intervals,
    # 0.2 and 1.0. Their median and mean are both 0.6,
    # nearest rank p10 is the 1st, 0.2, and p90 is the
    # 2nd, 1.0. Typical sampled fps is 1 / 0.6 = 1.7
    # rounded. First usable is 2.0 and last is 2.7, so
    # the stored span is 0.7 and overall stored fps is
    # 4 / 0.7 = 5.7 rounded, inflated by the duplicate
    # and backwards steps, while the full time range
    # from 1.5 to 2.7 is 1.2. Within 10 percent of 0.6
    # is 0.54 to 0.66, so neither interval counts.
    # Below half the median, under 0.3, counts the 0.2
    # interval, 1 of 2, 50 percent. Long gaps need over
    # twice 0.6, over 1.2, so none, and the longest
    # long gap is unavailable, not zero. Two intervals
    # is a small sample.
    messy = frame_sampling_audit([
        {"players": []},
        {"t": float("nan"), "players": []},
        "not a frame",
        {"t": True, "players": []},
        {"t": "1.0", "players": []},
        {"t": 2.0}, {"t": 2.0}, {"t": 1.5},
        {"t": 1.7}, {"t": 2.7}])
    assert messy["frames_total"] == 10
    assert messy["timed_frames"] == 5
    assert messy["unusable_frames_excluded"] == 5
    assert messy["first_t_s"] == 2.0
    assert messy["last_t_s"] == 2.7
    assert messy["min_t_s"] == 1.5
    assert messy["max_t_s"] == 2.7
    assert messy["stored_span_s"] == 0.7
    assert messy["time_range_s"] == 1.2
    assert messy["steps_total"] == 4
    assert messy["positive_steps"] == 2
    assert messy["duplicate_steps"] == 1
    assert messy["backwards_steps"] == 1
    assert messy["nonpositive_steps"] == 2
    assert messy["intervals"] == 2
    assert messy["median_interval_s"] == 0.6
    assert messy["mean_interval_s"] == 0.6
    assert messy["min_interval_s"] == 0.2
    assert messy["max_interval_s"] == 1.0
    assert messy["p10_interval_s"] == 0.2
    assert messy["p90_interval_s"] == 1.0
    assert messy["typical_sampled_fps_est"] == 1.7
    assert messy["overall_stored_fps_est"] == 5.7
    assert messy["intervals_within_tolerance"] == 0
    assert messy["intervals_within_tolerance_share_pct"] == 0.0
    assert messy["intervals_below_half_median"] == 1
    assert messy["intervals_below_half_median_share_pct"] == 50.0
    assert messy["long_gap_steps"] == 0
    assert messy["long_gap_share_pct"] == 0.0
    assert messy["longest_long_gap_s"] is None
    assert messy["long_gap_time_s"] == 0.0
    assert messy["long_gap_time_share_pct"] == 0.0
    assert messy["estimated_missing_sampled_frames"] == 0
    assert messy["small_sample"] is True
    # No frames, and input that is not a list or tuple
    # at all, invent no audit number and never raise.
    for empty in (frame_sampling_audit([]),
                  frame_sampling_audit(None),
                  frame_sampling_audit(123),
                  frame_sampling_audit("not frames")):
        assert empty["frames_total"] == 0
        assert empty["timed_frames"] == 0
        assert empty["unusable_frames_excluded"] == 0
        assert empty["first_t_s"] is None
        assert empty["last_t_s"] is None
        assert empty["stored_span_s"] is None
        assert empty["time_range_s"] is None
        assert empty["steps_total"] == 0
        assert empty["intervals"] == 0
        assert empty["median_interval_s"] is None
        assert empty["mean_interval_s"] is None
        assert empty["typical_sampled_fps_est"] is None
        assert empty["overall_stored_fps_est"] is None
        assert empty["intervals_within_tolerance_share_pct"] is None
        assert empty["long_gap_share_pct"] is None
        assert empty["longest_long_gap_s"] is None
        assert empty["long_gap_time_s"] is None
        assert empty["estimated_missing_sampled_frames"] == 0
        assert empty["small_sample"] is True
    # One timed frame has a span of zero and no interval,
    # so interval stats are unavailable, not zero. An
    # unusable threshold falls back to its default.
    single = frame_sampling_audit(
        [{"t": 3.5}], long_gap_multiple="wide",
        jitter_tolerance_pct=float("nan"))
    assert single["long_gap_multiple"] == 2.0
    assert single["jitter_tolerance_pct"] == 10.0
    assert single["timed_frames"] == 1
    assert single["first_t_s"] == 3.5
    assert single["last_t_s"] == 3.5
    assert single["stored_span_s"] == 0.0
    assert single["time_range_s"] == 0.0
    assert single["steps_total"] == 0
    assert single["median_interval_s"] is None
    assert single["typical_sampled_fps_est"] is None
    assert single["overall_stored_fps_est"] is None
    assert single["small_sample"] is True
    # All duplicate timestamps: steps exist but none is
    # positive, so there is no interval to summarise and
    # no frames per second to report.
    duplicates = frame_sampling_audit(
        [{"t": 1.0}, {"t": 1.0}, {"t": 1.0}])
    assert duplicates["steps_total"] == 2
    assert duplicates["duplicate_steps"] == 2
    assert duplicates["positive_steps"] == 0
    assert duplicates["median_interval_s"] is None
    assert duplicates["typical_sampled_fps_est"] is None
    assert duplicates["overall_stored_fps_est"] is None
    assert duplicates["long_gap_share_pct"] is None


def test_frame_sampling_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end. The
    # demo stores 151 frames every 0.2 s from 0 to 30 s,
    # so 150 positive intervals all 0.2, median, mean,
    # minimum, maximum, p10, and p90 all 0.2, typical
    # and overall sampled fps both 5, every interval
    # within tolerance, no duplicate, backwards, below
    # half median, or long gap steps, and nothing
    # estimated missing. That is a scale check on the
    # maths, not a timing quality claim about real
    # footage, and the demo source frame rate metadata
    # is 30, which sampled fps must not be confused
    # with.
    demo = demo_result()
    assert demo["version"] == 57
    assert "frame_sampling_audit" in demo
    audit = demo["frame_sampling_audit"]
    assert audit["frames_total"] == 151
    assert audit["timed_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["first_t_s"] == 0.0
    assert audit["last_t_s"] == 30.0
    assert audit["stored_span_s"] == 30.0
    assert audit["time_range_s"] == 30.0
    assert audit["steps_total"] == 150
    assert audit["positive_steps"] == 150
    assert audit["duplicate_steps"] == 0
    assert audit["backwards_steps"] == 0
    assert audit["intervals"] == 150
    assert audit["median_interval_s"] == 0.2
    assert audit["mean_interval_s"] == 0.2
    assert audit["min_interval_s"] == 0.2
    assert audit["max_interval_s"] == 0.2
    assert audit["p10_interval_s"] == 0.2
    assert audit["p90_interval_s"] == 0.2
    assert audit["typical_sampled_fps_est"] == 5.0
    assert audit["overall_stored_fps_est"] == 5.0
    assert audit["intervals_within_tolerance"] == 150
    assert audit["intervals_within_tolerance_share_pct"] == 100.0
    assert audit["intervals_below_half_median"] == 0
    assert audit["long_gap_steps"] == 0
    assert audit["long_gap_share_pct"] == 0.0
    assert audit["longest_long_gap_s"] is None
    assert audit["estimated_missing_sampled_frames"] == 0
    assert audit["small_sample"] is False


def test_detection_count_stability_audit_synthetic():
    from app import detection_count_stability_audit, VERSION
    assert VERSION == 57
    # Synthetic only. Team shape stats trust however
    # many players were stored each frame, but nothing
    # reported whether that count holds steady. Hand
    # check over 36 usable frames with stated counts in
    # stored order, timestamps every 0.2 s from t = 0:
    # 4, 8, 10, 20, 20, 20, 22, 18, 20, 0, 0, 6, 9,
    # 20, 21, 19, 20, 20, 30, 32, 20, 20, 16, 24, 20,
    # 20, 20, 12, 20, 20, 28, 20, 20, 18, 22, 20.
    # Sorted counts run 0, 0, 4, 6, 8, 9, 10, 12, 16,
    # 18, 18, 19, then seventeen 20s, then 21, 22, 22,
    # 24, 28, 30, 32. The middle two of 36 are both 20,
    # so the median count is 20. The counts sum to 639,
    # so the mean is 639 / 36 = 17.75, pulled below the
    # median by the low frames. Nearest rank
    # percentiles: the 10th is the 4th sorted count, 6,
    # and the 90th is the 33rd, 24. Exactly at the
    # median is 17 frames, 47.2 percent rounded.
    # Strictly below 20 is 12 frames, 33.3 percent, and
    # strictly above is 7, 19.4 percent. Low count is
    # at most half the median, at most 10, boundary
    # included, so 4, 8, 10, 0, 0, 6, and 9 count: 7
    # frames, 19.4 percent, including 2 zero detection
    # frames, 5.6 percent. High count is at least one
    # and a half times the median, at least 30, so 30
    # and 32 count: 2 frames, 5.6 percent, with the
    # exactly 30 frame included. Low runs are the first
    # three frames and then 0, 0, 6, 9, so 2 runs and
    # the longest is 4 frames, from t = 1.8 to t = 2.4,
    # a span of 0.6 s. Neighbouring changes: 35 steps,
    # 9 unchanged (25.7 percent), 16 increases (45.7
    # percent), 10 decreases (28.6 percent). Absolute
    # changes sum to 148, so the mean absolute change
    # is 148 / 35 = 4.23 rounded, the median absolute
    # change is 2, and the largest jump is 20, from 20
    # down to 0. Thirty six usable frames is not a
    # small sample.
    counts = [4, 8, 10, 20, 20, 20, 22, 18, 20, 0, 0, 6,
              9, 20, 21, 19, 20, 20, 30, 32, 20, 20, 16,
              24, 20, 20, 20, 12, 20, 20, 28, 20, 20, 18,
              22, 20]
    out = detection_count_stability_audit([
        {"t": round(index * 0.2, 2),
         "players": [{"track": track + 1,
                      "team": track % 2,
                      "pos": [10.0, 20.0]}
                     for track in range(count)],
         "ball": None}
        for index, count in enumerate(counts)])
    assert out["low_count_fraction"] == 0.5
    assert out["high_count_multiple"] == 1.5
    assert out["frames_total"] == 36
    assert out["usable_frames"] == 36
    assert out["unusable_frames_excluded"] == 0
    assert out["frames_bad_players"] == 0
    assert out["frames_with_usable_timestamp"] == 36
    assert out["player_entries"] == 639
    assert out["invalid_track_entries"] == 0
    assert out["invalid_position_entries"] == 0
    assert out["unknown_team_entries"] == 0
    assert out["duplicate_track_entries"] == 0
    assert out["frames_with_duplicate_track"] == 0
    assert out["detected_player_frames"] == 639
    assert out["median_count"] == 20.0
    assert out["mean_count"] == 17.75
    assert out["min_count"] == 0
    assert out["max_count"] == 32
    assert out["p10_count"] == 6
    assert out["p90_count"] == 24
    assert out["frames_at_median_count"] == 17
    assert out["frames_at_median_share_pct"] == 47.2
    assert out["frames_below_median"] == 12
    assert out["frames_below_median_share_pct"] == 33.3
    assert out["frames_above_median"] == 7
    assert out["frames_above_median_share_pct"] == 19.4
    assert out["low_count_threshold"] == 10.0
    assert out["frames_low_count"] == 7
    assert out["frames_low_count_share_pct"] == 19.4
    assert out["high_count_threshold"] == 30.0
    assert out["frames_high_count"] == 2
    assert out["frames_high_count_share_pct"] == 5.6
    assert out["frames_zero_detections"] == 2
    assert out["frames_zero_detections_share_pct"] == 5.6
    assert out["low_runs"] == 2
    assert out["longest_low_run_frames"] == 4
    assert out["longest_low_run_s"] == 0.6
    assert out["steps_total"] == 35
    assert out["unchanged_steps"] == 9
    assert out["unchanged_share_pct"] == 25.7
    assert out["increase_steps"] == 16
    assert out["increase_share_pct"] == 45.7
    assert out["decrease_steps"] == 10
    assert out["decrease_share_pct"] == 28.6
    assert out["mean_abs_change"] == 4.23
    assert out["median_abs_change"] == 2
    assert out["max_abs_change"] == 20
    assert out["small_sample"] is False
    assert "does not prove identities" in out["note"]
    assert "not a full team target" in out["note"]
    assert "Occlusion" in out["note"]
    assert "substitutions" in out["note"]
    assert "camera pan or zoom" in out["note"]
    assert "correct at clip" in out["note"]
    assert "small sample" in out["note"]


def test_detection_count_stability_audit_edges():
    from app import detection_count_stability_audit
    # Exclusions are counted, never guessed, and a bad
    # players value is never read as zero players. Seven
    # stored frames: a non dict entry, a frame whose
    # players value is a string, a frame with five
    # entries of which one is a duplicate id, one has
    # no track id, one has an unusable position, and
    # one has an unknown team but still counts, so its
    # count is 2 distinct usable ids from 3 usable
    # entries, a frame with an unusable timestamp whose
    # count of 2 still contributes, a frame whose
    # players value is None, then two empty frames at
    # t = 1.0 and t = 1.2. Usable counts in stored
    # order are 2, 2, 0, 0: median (0 + 2) / 2 = 1, so
    # no frame sits exactly at the median, 2 frames are
    # below it and 2 above, mean 1, minimum 0, maximum
    # 2, nearest rank p10 the 1st sorted count, 0, and
    # p90 the 4th, 2. Low count is at most half of 1,
    # at most 0.5, so the two zero frames are low and
    # form one run of 2 frames spanning 1.2 - 1.0 =
    # 0.2 s. High count is at least 1.5, so the two
    # frames with count 2 are high. Steps only join
    # neighbouring usable frames: 2 to 2 and 0 to 0,
    # because the excluded None players frame breaks
    # the step between the second usable frame and the
    # first empty frame, so 2 steps, both unchanged,
    # mean and largest absolute change 0. Unusable
    # thresholds fall back to their defaults. Four
    # usable frames is a small sample.
    messy = detection_count_stability_audit([
        "not a frame",
        {"t": 0.0, "players": "bad"},
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 1, "team": 0, "pos": [11, 10]},
            {"track": None, "team": 0, "pos": [12, 10]},
            {"track": 2, "team": 0, "pos": ["x", 10]},
            {"track": 3, "team": 9, "pos": [13, 10]}]},
        {"t": "bad", "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 2, "team": 1, "pos": [30, 10]}]},
        {"t": 0.6, "players": None},
        {"t": 1.0, "players": []},
        {"t": 1.2, "players": []}],
        low_count_fraction="half",
        high_count_multiple=float("nan"))
    assert messy["low_count_fraction"] == 0.5
    assert messy["high_count_multiple"] == 1.5
    assert messy["frames_total"] == 7
    assert messy["usable_frames"] == 4
    assert messy["unusable_frames_excluded"] == 3
    assert messy["frames_bad_players"] == 2
    assert messy["frames_with_usable_timestamp"] == 3
    assert messy["player_entries"] == 5
    assert messy["invalid_track_entries"] == 1
    assert messy["invalid_position_entries"] == 1
    assert messy["unknown_team_entries"] == 1
    assert messy["duplicate_track_entries"] == 1
    assert messy["frames_with_duplicate_track"] == 1
    assert messy["detected_player_frames"] == 4
    assert messy["median_count"] == 1.0
    assert messy["mean_count"] == 1.0
    assert messy["min_count"] == 0
    assert messy["max_count"] == 2
    assert messy["p10_count"] == 0
    assert messy["p90_count"] == 2
    assert messy["frames_at_median_count"] == 0
    assert messy["frames_at_median_share_pct"] == 0.0
    assert messy["frames_below_median"] == 2
    assert messy["frames_below_median_share_pct"] == 50.0
    assert messy["frames_above_median"] == 2
    assert messy["frames_above_median_share_pct"] == 50.0
    assert messy["low_count_threshold"] == 0.5
    assert messy["frames_low_count"] == 2
    assert messy["frames_low_count_share_pct"] == 50.0
    assert messy["high_count_threshold"] == 1.5
    assert messy["frames_high_count"] == 2
    assert messy["frames_high_count_share_pct"] == 50.0
    assert messy["frames_zero_detections"] == 2
    assert messy["frames_zero_detections_share_pct"] == 50.0
    assert messy["low_runs"] == 1
    assert messy["longest_low_run_frames"] == 2
    assert messy["longest_low_run_s"] == 0.2
    assert messy["steps_total"] == 2
    assert messy["unchanged_steps"] == 2
    assert messy["unchanged_share_pct"] == 100.0
    assert messy["increase_steps"] == 0
    assert messy["decrease_steps"] == 0
    assert messy["mean_abs_change"] == 0.0
    assert messy["median_abs_change"] == 0.0
    assert messy["max_abs_change"] == 0
    assert messy["small_sample"] is True


def test_detection_count_stability_audit_empty():
    from app import detection_count_stability_audit
    # No frames, and input that is not a list or tuple
    # at all, invent no audit number and never raise.
    for empty in (detection_count_stability_audit([]),
                  detection_count_stability_audit(None),
                  detection_count_stability_audit(123),
                  detection_count_stability_audit("not frames")):
        assert empty["frames_total"] == 0
        assert empty["usable_frames"] == 0
        assert empty["unusable_frames_excluded"] == 0
        assert empty["detected_player_frames"] == 0
        assert empty["median_count"] is None
        assert empty["mean_count"] is None
        assert empty["min_count"] is None
        assert empty["max_count"] is None
        assert empty["p10_count"] is None
        assert empty["p90_count"] is None
        assert empty["frames_at_median_share_pct"] is None
        assert empty["low_count_threshold"] is None
        assert empty["frames_low_count"] == 0
        assert empty["frames_low_count_share_pct"] is None
        assert empty["high_count_threshold"] is None
        assert empty["frames_high_count"] is None
        assert empty["frames_high_count_share_pct"] is None
        assert empty["longest_low_run_frames"] == 0
        assert empty["longest_low_run_s"] is None
        assert empty["steps_total"] == 0
        assert empty["unchanged_share_pct"] is None
        assert empty["mean_abs_change"] is None
        assert empty["max_abs_change"] is None
        assert empty["small_sample"] is True
    # Frames that are all unusable are counted as
    # excluded, not as zero detection frames.
    no_usable = detection_count_stability_audit(
        [{"t": 0.0}, {"t": 0.2, "players": "bad"}, 42])
    assert no_usable["frames_total"] == 3
    assert no_usable["usable_frames"] == 0
    assert no_usable["unusable_frames_excluded"] == 3
    assert no_usable["frames_bad_players"] == 2
    assert no_usable["frames_zero_detections"] == 0
    assert no_usable["median_count"] is None
    # A median count of zero: every frame is at the
    # median, low, and zero detection, the longest low
    # run is all 3 frames spanning 0.4 s, and the high
    # threshold is unavailable rather than zero, which
    # would label every frame high.
    zeros = detection_count_stability_audit(
        [{"t": t, "players": []} for t in (0.0, 0.2, 0.4)])
    assert zeros["usable_frames"] == 3
    assert zeros["median_count"] == 0.0
    assert zeros["mean_count"] == 0.0
    assert zeros["frames_at_median_count"] == 3
    assert zeros["frames_at_median_share_pct"] == 100.0
    assert zeros["low_count_threshold"] == 0.0
    assert zeros["frames_low_count"] == 3
    assert zeros["high_count_threshold"] is None
    assert zeros["frames_high_count"] is None
    assert zeros["frames_high_count_share_pct"] is None
    assert zeros["frames_zero_detections"] == 3
    assert zeros["low_runs"] == 1
    assert zeros["longest_low_run_frames"] == 3
    assert zeros["longest_low_run_s"] == 0.4
    assert zeros["steps_total"] == 2
    assert zeros["unchanged_share_pct"] == 100.0
    assert zeros["small_sample"] is True
    # One usable frame has a count but no neighbouring
    # pair, so change stats are unavailable, not zero,
    # and there is no low run span to report.
    single = detection_count_stability_audit([{
        "t": 2.0,
        "players": [{"track": track, "team": 0,
                     "pos": [10, 10]}
                    for track in range(1, 6)]}])
    assert single["usable_frames"] == 1
    assert single["median_count"] == 5
    assert single["mean_count"] == 5.0
    assert single["frames_at_median_share_pct"] == 100.0
    assert single["frames_low_count"] == 0
    assert single["longest_low_run_frames"] == 0
    assert single["longest_low_run_s"] is None
    assert single["steps_total"] == 0
    assert single["unchanged_share_pct"] is None
    assert single["mean_abs_change"] is None
    assert single["median_abs_change"] is None
    assert single["max_abs_change"] is None
    assert single["small_sample"] is True


def test_detection_count_stability_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end. The
    # demo stores 151 frames with all 22 simulated
    # players in every frame, so the median, mean,
    # minimum, maximum, p10, and p90 counts are all 22,
    # every frame sits exactly at the median count, no
    # frame is low, high, or zero detection, there is
    # no low run, and all 150 neighbouring steps are
    # unchanged with mean and largest absolute change
    # 0. That is a scale check on the maths, not a
    # detection quality claim about real footage, where
    # the camera crop alone keeps the visible count
    # below 22 for much of a clip.
    demo = demo_result()
    assert demo["version"] == 57
    assert "detection_count_stability_audit" in demo
    audit = demo["detection_count_stability_audit"]
    assert audit["frames_total"] == 151
    assert audit["usable_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["frames_bad_players"] == 0
    assert audit["frames_with_usable_timestamp"] == 151
    assert audit["player_entries"] == 3322
    assert audit["detected_player_frames"] == 3322
    assert audit["median_count"] == 22
    assert audit["mean_count"] == 22.0
    assert audit["min_count"] == 22
    assert audit["max_count"] == 22
    assert audit["p10_count"] == 22
    assert audit["p90_count"] == 22
    assert audit["frames_at_median_count"] == 151
    assert audit["frames_at_median_share_pct"] == 100.0
    assert audit["frames_below_median"] == 0
    assert audit["frames_above_median"] == 0
    assert audit["low_count_threshold"] == 11.0
    assert audit["frames_low_count"] == 0
    assert audit["high_count_threshold"] == 33.0
    assert audit["frames_high_count"] == 0
    assert audit["frames_zero_detections"] == 0
    assert audit["low_runs"] == 0
    assert audit["longest_low_run_frames"] == 0
    assert audit["longest_low_run_s"] is None
    assert audit["steps_total"] == 150
    assert audit["unchanged_steps"] == 150
    assert audit["unchanged_share_pct"] == 100.0
    assert audit["increase_steps"] == 0
    assert audit["decrease_steps"] == 0
    assert audit["mean_abs_change"] == 0.0
    assert audit["median_abs_change"] == 0.0
    assert audit["max_abs_change"] == 0
    assert audit["small_sample"] is False


def test_pitch_bounds_audit_synthetic():
    from app import pitch_bounds_audit, VERSION
    assert VERSION == 57
    # Synthetic only. Every shape and third stat trusts
    # stored positions sit on the 105 by 68 pitch, but
    # nothing reported how many fall outside it. Hand
    # check over 40 usable frames with 5 player entries
    # each, tracks 1 to 5, so 200 player entries. The
    # first 30 frames are all inside with an inside
    # ball. The last 10 frames, in order, hold these
    # entries with tracks 1 to 5 in listed order and
    # inside fillers where not stated: frame 31 has
    # (-2, 34), (107, 34), (52, -1), (52, 69), and one
    # inside, so 4 outside with overshoots 2, 2, 1, 1.
    # Frame 32 has (-6, 34), overshoot 6, far outside.
    # Frame 33 has (110, 72), overshoot max(5, 5) = 5,
    # outside but not far, counted high x and high y.
    # Frame 34 has (-3, -4), overshoot 4, low x and
    # low y. Frame 35 has (105, 68) and (0, 0), both
    # on the boundary and inside. Frame 36 has
    # (52, 74) and (52, -6), overshoots 6 and 6, both
    # far. Frame 37 is all inside. Frame 38 has
    # (-0.5, 34), overshoot 0.5. Frame 39 has
    # (105.5, 34), overshoot 0.5. Frame 40 is all
    # inside. Outside entries total 4 + 1 + 1 + 1 + 2
    # + 1 + 1 = 11 of 200, 5.5 percent, in 7 of 40
    # frames, 17.5 percent. Sides: low x 4 (frames
    # 31, 32, 34, 38), high x 3 (31, 33, 39), low y 3
    # (31, 34, 36), high y 3 (31, 33, 36), summing to
    # 13 because the two corner entries count twice.
    # Overshoots are 2, 2, 1, 1, 6, 5, 4, 6, 6, 0.5,
    # 0.5, summing to 34, so the mean is 34 / 11
    # = 3.09 rounded, the sorted middle is 2, the
    # largest is 6, and far outside, strictly over
    # 5 m, is the three 6 m entries, 27.3 percent of
    # outside entries. Outside tracks are 1, 2, 3, 4
    # in frame 31, then 1, 1, 1, 1 and 2, 1, and 1, so
    # 4 distinct tracks of 5 ever outside, 80 percent.
    # Observed player range is x from -6 to 110 and y
    # from -6 to 74. Balls: 30 inside in the base
    # frames, then (-1, 34) outside by 1, inside,
    # (112, 34) outside by 7 and far, no ball, the
    # boundary point (105, 68) inside, a bad ball
    # value, (52, -2) outside by 2, then three inside.
    # So 38 ball samples, 1 frame with no ball, 1 bad
    # ball, 3 outside of 38, 7.9 percent, sides low x
    # 1, high x 1, low y 1, high y 0, overshoots 1, 7,
    # and 2 with median 2, mean 10 / 3 = 3.33 rounded,
    # largest 7, and 1 far sample, 33.3 percent of
    # outside samples. Forty usable frames is not a
    # small sample.
    inside = [(10.0, 10.0), (30.0, 20.0), (52.0, 34.0),
              (70.0, 40.0), (90.0, 50.0)]

    def frame(positions, ball):
        return {"t": 0.0,
                "players": [{"track": index + 1,
                             "team": index % 2,
                             "pos": list(pos)}
                            for index, pos
                            in enumerate(positions)],
                "ball": ball}

    frames = [frame(inside, [52.0, 34.0])
              for _ in range(30)]
    frames += [
        frame([(-2, 34), (107, 34), (52, -1), (52, 69),
               (52, 34)], [-1, 34]),
        frame([(-6, 34)] + inside[1:], [52, 34]),
        frame([(110, 72)] + inside[1:], [112, 34]),
        frame([(-3, -4)] + inside[1:], None),
        frame([(105, 68), (0, 0)] + inside[2:], [105, 68]),
        frame([(52, 74), (52, -6)] + inside[2:], "bad"),
        frame(inside, [52, -2]),
        frame([(-0.5, 34)] + inside[1:], [52, 34]),
        frame([(105.5, 34)] + inside[1:], [52, 34]),
        frame(inside, [52, 34]),
    ]
    out = pitch_bounds_audit(frames)
    assert out["pitch_w_m"] == 105.0
    assert out["pitch_h_m"] == 68.0
    assert out["far_outside_m"] == 5.0
    assert out["frames_total"] == 40
    assert out["usable_frames"] == 40
    assert out["unusable_frames_excluded"] == 0
    assert out["frames_bad_players"] == 0
    assert out["player_entries"] == 200
    assert out["invalid_track_entries"] == 0
    assert out["invalid_position_entries"] == 0
    assert out["unknown_team_entries"] == 0
    assert out["duplicate_track_entries"] == 0
    assert out["frames_with_duplicate_track"] == 0
    assert out["player_entries_inside"] == 189
    assert out["player_entries_outside"] == 11
    assert out["player_outside_share_pct"] == 5.5
    assert out["frames_with_outside_player"] == 7
    assert out["frames_with_outside_player_share_pct"] == 17.5
    assert out["player_outside_low_x"] == 4
    assert out["player_outside_high_x"] == 3
    assert out["player_outside_low_y"] == 3
    assert out["player_outside_high_y"] == 3
    assert out["player_overshoot_median_m"] == 2.0
    assert out["player_overshoot_mean_m"] == 3.09
    assert out["player_overshoot_max_m"] == 6.0
    assert out["player_far_outside_entries"] == 3
    assert out["player_far_outside_share_of_outside_pct"] == 27.3
    assert out["distinct_tracks"] == 5
    assert out["distinct_tracks_ever_outside"] == 4
    assert out["distinct_tracks_ever_outside_share_pct"] == 80.0
    assert out["player_min_x_m"] == -6.0
    assert out["player_max_x_m"] == 110.0
    assert out["player_min_y_m"] == -6.0
    assert out["player_max_y_m"] == 74.0
    assert out["ball_samples"] == 38
    assert out["frames_no_ball"] == 1
    assert out["frames_bad_ball"] == 1
    assert out["ball_inside"] == 35
    assert out["ball_outside"] == 3
    assert out["ball_outside_share_pct"] == 7.9
    assert out["ball_outside_low_x"] == 1
    assert out["ball_outside_high_x"] == 1
    assert out["ball_outside_low_y"] == 1
    assert out["ball_outside_high_y"] == 0
    assert out["ball_overshoot_median_m"] == 2.0
    assert out["ball_overshoot_mean_m"] == 3.33
    assert out["ball_overshoot_max_m"] == 7.0
    assert out["ball_far_outside_samples"] == 1
    assert out["ball_far_outside_share_of_outside_pct"] == 33.3
    assert out["small_sample"] is False
    assert "does not prove" in out["note"]
    assert "throw in" in out["note"]
    assert "extrapolation beyond the landmarks" in out["note"]
    assert "does not prove calibration is right" in out["note"]
    assert "small sample" in out["note"]


def test_pitch_bounds_audit_edges():
    from app import pitch_bounds_audit
    # Exclusions are counted, never guessed, and a bad
    # players value is never read as an empty pitch.
    # Five stored frames: a non dict entry, a frame
    # whose players value is a string with an outside
    # ball that is not audited because the frame is
    # excluded, a frame with five entries of which one
    # is a duplicate id outside, one has no track id,
    # one has an unusable position, and one has an
    # unknown team outside but still counts, so 3
    # usable entries, all 3 of them outside: track 1
    # at (-1, 10) with overshoot 1, its duplicate at
    # (-9, 10) with overshoot 9 and far, and track 3
    # at (50, 70) with overshoot 2. Overshoots 1, 9, 2 sort to 1, 2,
    # 9, so the median is 2, the mean is 12 / 3 = 4,
    # the largest is 9, and 1 of 3 is far, 33.3
    # percent. Sides are low x 2 and high y 1.
    # The ball in that frame is (50, 34), inside. Then
    # a frame with one boundary player, track 4, at
    # (0, 68),
    # inside, and no ball key at all, and a frame with
    # no players and a bad ball value. Usable frames
    # are 3, player entries 4 with 1 inside and 3
    # outside, 75 percent, frames with an outside
    # player 1 of 3, 33.3 percent, observed range x
    # from -9 to 50 and y from 10 to 70. Ball samples
    # 1, inside, so ball outside share is 0 and ball
    # overshoot stats are unavailable, not zero. An
    # unusable far threshold falls back to 5. Three
    # usable frames is a small sample.
    messy = pitch_bounds_audit([
        "not a frame",
        {"t": 0.0, "players": "bad", "ball": [-50, 34]},
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [-1, 10]},
            {"track": 1, "team": 0, "pos": [-9, 10]},
            {"track": None, "team": 0, "pos": [12, 10]},
            {"track": 2, "team": 0, "pos": ["x", 10]},
            {"track": 3, "team": 9, "pos": [50, 70]}],
         "ball": [50, 34]},
        {"t": 0.2, "players": [
            {"track": 4, "team": 1, "pos": [0, 68]}]},
        {"t": 0.4, "players": [], "ball": [52]}],
        far_outside_m=float("nan"))
    assert messy["far_outside_m"] == 5.0
    assert messy["frames_total"] == 5
    assert messy["usable_frames"] == 3
    assert messy["unusable_frames_excluded"] == 2
    assert messy["frames_bad_players"] == 1
    assert messy["player_entries"] == 4
    assert messy["invalid_track_entries"] == 1
    assert messy["invalid_position_entries"] == 1
    assert messy["unknown_team_entries"] == 1
    assert messy["duplicate_track_entries"] == 1
    assert messy["frames_with_duplicate_track"] == 1
    assert messy["player_entries_inside"] == 1
    assert messy["player_entries_outside"] == 3
    assert messy["player_outside_share_pct"] == 75.0
    assert messy["frames_with_outside_player"] == 1
    assert messy["frames_with_outside_player_share_pct"] == 33.3
    assert messy["player_outside_low_x"] == 2
    assert messy["player_outside_high_x"] == 0
    assert messy["player_outside_low_y"] == 0
    assert messy["player_outside_high_y"] == 1
    assert messy["player_overshoot_median_m"] == 2.0
    assert messy["player_overshoot_mean_m"] == 4.0
    assert messy["player_overshoot_max_m"] == 9.0
    assert messy["player_far_outside_entries"] == 1
    assert messy["player_far_outside_share_of_outside_pct"] == 33.3
    assert messy["distinct_tracks"] == 3
    assert messy["distinct_tracks_ever_outside"] == 2
    assert messy["distinct_tracks_ever_outside_share_pct"] == 66.7
    assert messy["player_min_x_m"] == -9.0
    assert messy["player_max_x_m"] == 50.0
    assert messy["player_min_y_m"] == 10.0
    assert messy["player_max_y_m"] == 70.0
    assert messy["ball_samples"] == 1
    assert messy["frames_no_ball"] == 1
    assert messy["frames_bad_ball"] == 1
    assert messy["ball_inside"] == 1
    assert messy["ball_outside"] == 0
    assert messy["ball_outside_share_pct"] == 0.0
    assert messy["ball_overshoot_median_m"] is None
    assert messy["ball_overshoot_mean_m"] is None
    assert messy["ball_overshoot_max_m"] is None
    assert messy["ball_far_outside_samples"] == 0
    assert messy["ball_far_outside_share_of_outside_pct"] is None
    assert messy["small_sample"] is True


def test_pitch_bounds_audit_empty():
    from app import pitch_bounds_audit
    # No frames, and input that is not a list or tuple
    # at all, invent no audit number and never raise.
    for empty in (pitch_bounds_audit([]),
                  pitch_bounds_audit(None),
                  pitch_bounds_audit(123),
                  pitch_bounds_audit("not frames")):
        assert empty["frames_total"] == 0
        assert empty["usable_frames"] == 0
        assert empty["unusable_frames_excluded"] == 0
        assert empty["player_entries"] == 0
        assert empty["player_entries_outside"] == 0
        assert empty["player_outside_share_pct"] is None
        assert empty["frames_with_outside_player_share_pct"] is None
        assert empty["player_overshoot_median_m"] is None
        assert empty["player_overshoot_max_m"] is None
        assert empty["player_far_outside_share_of_outside_pct"] is None
        assert empty["distinct_tracks"] == 0
        assert empty["distinct_tracks_ever_outside_share_pct"] is None
        assert empty["player_min_x_m"] is None
        assert empty["player_max_y_m"] is None
        assert empty["ball_samples"] == 0
        assert empty["ball_outside_share_pct"] is None
        assert empty["ball_overshoot_max_m"] is None
        assert empty["small_sample"] is True
    # Frames that are all unusable are counted as
    # excluded, and their ball values are not audited.
    no_usable = pitch_bounds_audit(
        [{"t": 0.0, "ball": [-5, 34]},
         {"t": 0.2, "players": "bad", "ball": [52, 34]},
         42])
    assert no_usable["frames_total"] == 3
    assert no_usable["usable_frames"] == 0
    assert no_usable["unusable_frames_excluded"] == 3
    assert no_usable["frames_bad_players"] == 2
    assert no_usable["ball_samples"] == 0
    assert no_usable["player_outside_share_pct"] is None
    # Every position inside: outside shares are a real
    # zero, but overshoot stats stay unavailable
    # because no overshoot was observed.
    inside = pitch_bounds_audit([{
        "t": 0.0,
        "players": [{"track": track, "team": 0,
                     "pos": [10 * track, 34]}
                    for track in range(1, 6)],
        "ball": [52, 34]}])
    assert inside["usable_frames"] == 1
    assert inside["player_entries"] == 5
    assert inside["player_entries_inside"] == 5
    assert inside["player_entries_outside"] == 0
    assert inside["player_outside_share_pct"] == 0.0
    assert inside["frames_with_outside_player"] == 0
    assert inside["player_overshoot_median_m"] is None
    assert inside["player_overshoot_mean_m"] is None
    assert inside["player_overshoot_max_m"] is None
    assert inside["player_far_outside_entries"] == 0
    assert inside["distinct_tracks_ever_outside"] == 0
    assert inside["player_min_x_m"] == 10.0
    assert inside["player_max_x_m"] == 50.0
    assert inside["ball_outside"] == 0
    assert inside["ball_outside_share_pct"] == 0.0
    assert inside["small_sample"] is True


def test_pitch_bounds_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end. The
    # demo stores 151 frames with all 22 simulated
    # players clipped inside the pitch in every frame
    # and a simulated ball that stays inside, so all
    # 3322 player entries and all 151 ball samples are
    # inside, no frame has an outside player, no track
    # is ever outside, and the overshoot stats are
    # unavailable rather than zero. That is a scale
    # check on the maths, not a calibration claim
    # about real footage, where players step off the
    # pitch and the ball leaves play.
    demo = demo_result()
    assert demo["version"] == 57
    assert "pitch_bounds_audit" in demo
    audit = demo["pitch_bounds_audit"]
    assert audit["frames_total"] == 151
    assert audit["usable_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["frames_bad_players"] == 0
    assert audit["player_entries"] == 3322
    assert audit["player_entries_inside"] == 3322
    assert audit["player_entries_outside"] == 0
    assert audit["player_outside_share_pct"] == 0.0
    assert audit["frames_with_outside_player"] == 0
    assert audit["frames_with_outside_player_share_pct"] == 0.0
    assert audit["player_outside_low_x"] == 0
    assert audit["player_outside_high_x"] == 0
    assert audit["player_outside_low_y"] == 0
    assert audit["player_outside_high_y"] == 0
    assert audit["player_overshoot_median_m"] is None
    assert audit["player_overshoot_mean_m"] is None
    assert audit["player_overshoot_max_m"] is None
    assert audit["player_far_outside_entries"] == 0
    assert audit["distinct_tracks"] == 22
    assert audit["distinct_tracks_ever_outside"] == 0
    assert 0.0 <= audit["player_min_x_m"]
    assert audit["player_max_x_m"] <= 105.0
    assert 0.0 <= audit["player_min_y_m"]
    assert audit["player_max_y_m"] <= 68.0
    assert audit["ball_samples"] == 151
    assert audit["frames_no_ball"] == 0
    assert audit["frames_bad_ball"] == 0
    assert audit["ball_inside"] == 151
    assert audit["ball_outside"] == 0
    assert audit["ball_outside_share_pct"] == 0.0
    assert audit["ball_overshoot_max_m"] is None
    assert audit["ball_far_outside_samples"] == 0
    assert audit["small_sample"] is False


def test_player_motion_audit_synthetic():
    from app import player_motion_audit, VERSION
    assert VERSION == 57
    # Synthetic only. Distance and top speed silently
    # drop track steps implying over 11 m/s, but nothing
    # reported how many stored steps that gate removes.
    # Hand check over 40 usable frames half a second
    # apart, t = 0.5 * i for i in 0 to 39, with 5
    # tracks in every frame, so 200 entries, 200
    # appearances, and 39 consecutive pairs per track,
    # 195 appearance pairs, all with dt 0.5 so all 195
    # are speed pairs. Track 1 moves 1 m per frame, so
    # 2 m/s. Track 2 never moves, 0 m/s. Track 3
    # alternates 2.5 m, so 5 m/s. Track 4 alternates
    # 6 m, so 12 m/s and every pair flagged. Track 5
    # alternates 5.5 m, so exactly 11 m/s and no pair
    # flagged, because the flag is strictly above 11.
    # Speeds are 39 each of 0, 2, 5, 11, and 12, so
    # the median is 5, the mean is 30 / 5 = 6, and the
    # largest is 12. Step distances are 39 each of 0,
    # 1, 2.5, 5.5, and 6, so the median is 2.5, the
    # mean is 15 / 5 = 3, the largest is 6, and the
    # total is 39 * 15 = 585 m. Flagged pairs are the
    # 39 track 4 pairs, 20 percent of 195, carrying
    # 39 * 6 = 234 m, 40 percent of 585 m. One of 5
    # tracks with speed pairs carries a flagged pair,
    # 20 percent, and the most flagged pairs on one
    # track is 39. One hundred ninety five speed pairs
    # is not a small sample.
    frames = []
    for i in range(40):
        frames.append({
            "t": 0.5 * i,
            "players": [
                {"track": 1, "team": 0,
                 "pos": [10.0 + i, 10.0]},
                {"track": 2, "team": 0,
                 "pos": [30.0, 20.0]},
                {"track": 3, "team": 1,
                 "pos": [52.5 if i % 2 else 50.0, 30.0]},
                {"track": 4, "team": 1,
                 "pos": [46.0 if i % 2 else 40.0, 40.0]},
                {"track": 5, "team": 0,
                 "pos": [65.5 if i % 2 else 60.0, 50.0]},
            ],
            "ball": [52.0, 34.0]})
    out = player_motion_audit(frames)
    assert out["jump_speed_mps"] == 11.0
    assert out["max_pair_gap_s"] == 1.0
    assert out["frames_total"] == 40
    assert out["usable_frames"] == 40
    assert out["unusable_frames_excluded"] == 0
    assert out["frames_bad_players"] == 0
    assert out["frames_bad_time"] == 0
    assert out["player_entries"] == 200
    assert out["invalid_track_entries"] == 0
    assert out["invalid_position_entries"] == 0
    assert out["unknown_team_entries"] == 0
    assert out["duplicate_track_entries"] == 0
    assert out["frames_with_duplicate_track"] == 0
    assert out["distinct_tracks"] == 5
    assert out["appearances"] == 200
    assert out["tracks_with_speed_pairs"] == 5
    assert out["appearance_pairs"] == 195
    assert out["speed_pairs"] == 195
    assert out["pairs_excluded_long_gap"] == 0
    assert out["pairs_excluded_nonpositive_dt"] == 0
    assert out["median_implied_speed_mps"] == 5.0
    assert out["mean_implied_speed_mps"] == 6.0
    assert out["max_implied_speed_mps"] == 12.0
    assert out["median_step_distance_m"] == 2.5
    assert out["mean_step_distance_m"] == 3.0
    assert out["max_step_distance_m"] == 6.0
    assert out["total_step_distance_m"] == 585.0
    assert out["flagged_jump_pairs"] == 39
    assert out["flagged_jump_share_pct"] == 20.0
    assert out["flagged_distance_m"] == 234.0
    assert out["flagged_distance_share_pct"] == 40.0
    assert out["tracks_with_flagged_pair"] == 1
    assert out["tracks_with_flagged_share_pct"] == 20.0
    assert out["max_flagged_pairs_per_track"] == 39
    assert out["small_sample"] is False
    assert "does not prove" in out["note"]
    assert "exactly 11 is not flagged" in out["note"]
    assert "id swap" in out["note"]
    assert "small sample" in out["note"]


def test_player_motion_audit_edges():
    from app import player_motion_audit
    # Exclusions are counted, never guessed. Eight
    # stored frames: a non dict entry, a frame whose
    # players value is a string, and a frame with a
    # usable players list but an unusable t value are
    # excluded by cause. Then five usable frames carry
    # tracks 1 and 3. At t 0 track 1 is at (10, 10)
    # with a duplicate entry at (20, 10) that adds an
    # entry but no appearance and no self pair, one
    # entry has no track id, one has an unusable
    # position, and track 3 has an unknown team at
    # (50, 34) and still counts. At t 0.5 track 1 is
    # at (16, 10), a 6 m step in 0.5 s, so 12 m/s and
    # flagged, and track 3 is unmoved, 0 m/s. At t 0.5
    # again both tracks move but dt is 0, so both
    # pairs are nonpositive and get no speed. At t 2.0
    # dt is 1.5 s, so both pairs are long gap pairs
    # and get no speed. At t 2.5 track 1 steps 3 m in
    # 0.5 s, so 6 m/s, and track 3 is unmoved. So 11
    # entries, 10 appearances, 8 appearance pairs, 4
    # speed pairs with speeds 12, 6, 0, and 0: median
    # 3, mean 4.5, largest 12. Step distances 6, 3, 0,
    # and 0: median 1.5, mean 2.25, largest 6, total
    # 9 m. One flagged pair of 4 is 25 percent,
    # carrying 6 of 9 m, 66.7 percent. One of 2 tracks
    # carries a flagged pair, 50 percent, most on one
    # track is 1. Unusable threshold and gap values
    # fall back to 11 and 1. Four speed pairs is a
    # small sample.
    messy = player_motion_audit([
        "not a frame",
        {"t": 0.0, "players": "bad"},
        {"t": "soon", "players": []},
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 1, "team": 0, "pos": [20, 10]},
            {"track": None, "team": 0, "pos": [12, 10]},
            {"track": 2, "team": 0, "pos": ["x", 10]},
            {"track": 3, "team": 9, "pos": [50, 34]}]},
        {"t": 0.5, "players": [
            {"track": 1, "team": 0, "pos": [16, 10]},
            {"track": 3, "team": 9, "pos": [50, 34]}]},
        {"t": 0.5, "players": [
            {"track": 1, "team": 0, "pos": [16, 13]},
            {"track": 3, "team": 9, "pos": [53, 34]}]},
        {"t": 2.0, "players": [
            {"track": 1, "team": 0, "pos": [16, 13]},
            {"track": 3, "team": 9, "pos": [53, 38]}]},
        {"t": 2.5, "players": [
            {"track": 1, "team": 0, "pos": [19, 13]},
            {"track": 3, "team": 9, "pos": [53, 38]}]},
    ], jump_speed_mps=float("nan"), max_pair_gap_s=-1)
    assert messy["jump_speed_mps"] == 11.0
    assert messy["max_pair_gap_s"] == 1.0
    assert messy["frames_total"] == 8
    assert messy["usable_frames"] == 5
    assert messy["unusable_frames_excluded"] == 3
    assert messy["frames_bad_players"] == 1
    assert messy["frames_bad_time"] == 1
    assert messy["player_entries"] == 11
    assert messy["invalid_track_entries"] == 1
    assert messy["invalid_position_entries"] == 1
    assert messy["unknown_team_entries"] == 5
    assert messy["duplicate_track_entries"] == 1
    assert messy["frames_with_duplicate_track"] == 1
    assert messy["distinct_tracks"] == 2
    assert messy["appearances"] == 10
    assert messy["tracks_with_speed_pairs"] == 2
    assert messy["appearance_pairs"] == 8
    assert messy["speed_pairs"] == 4
    assert messy["pairs_excluded_long_gap"] == 2
    assert messy["pairs_excluded_nonpositive_dt"] == 2
    assert messy["median_implied_speed_mps"] == 3.0
    assert messy["mean_implied_speed_mps"] == 4.5
    assert messy["max_implied_speed_mps"] == 12.0
    assert messy["median_step_distance_m"] == 1.5
    assert messy["mean_step_distance_m"] == 2.25
    assert messy["max_step_distance_m"] == 6.0
    assert messy["total_step_distance_m"] == 9.0
    assert messy["flagged_jump_pairs"] == 1
    assert messy["flagged_jump_share_pct"] == 25.0
    assert messy["flagged_distance_m"] == 6.0
    assert messy["flagged_distance_share_pct"] == 66.7
    assert messy["tracks_with_flagged_pair"] == 1
    assert messy["tracks_with_flagged_share_pct"] == 50.0
    assert messy["max_flagged_pairs_per_track"] == 1
    assert messy["small_sample"] is True


def test_player_motion_audit_empty():
    from app import player_motion_audit
    # No frames, and input that is not a list or tuple
    # at all, invent no audit number and never raise.
    for empty in (player_motion_audit([]),
                  player_motion_audit(None),
                  player_motion_audit(123),
                  player_motion_audit("not frames")):
        assert empty["frames_total"] == 0
        assert empty["usable_frames"] == 0
        assert empty["unusable_frames_excluded"] == 0
        assert empty["player_entries"] == 0
        assert empty["distinct_tracks"] == 0
        assert empty["appearances"] == 0
        assert empty["appearance_pairs"] == 0
        assert empty["speed_pairs"] == 0
        assert empty["median_implied_speed_mps"] is None
        assert empty["mean_implied_speed_mps"] is None
        assert empty["max_implied_speed_mps"] is None
        assert empty["total_step_distance_m"] is None
        assert empty["flagged_jump_pairs"] == 0
        assert empty["flagged_jump_share_pct"] is None
        assert empty["flagged_distance_m"] is None
        assert empty["flagged_distance_share_pct"] is None
        assert empty["tracks_with_flagged_share_pct"] is None
        assert empty["max_flagged_pairs_per_track"] is None
        assert empty["small_sample"] is True
    # Frames that are all unusable are counted as
    # excluded by cause and form no pair.
    no_usable = player_motion_audit(
        [{"t": 0.0},
         {"players": []},
         42])
    assert no_usable["frames_total"] == 3
    assert no_usable["usable_frames"] == 0
    assert no_usable["unusable_frames_excluded"] == 3
    assert no_usable["frames_bad_players"] == 1
    assert no_usable["frames_bad_time"] == 1
    assert no_usable["speed_pairs"] == 0
    # One track standing still for two frames: the
    # implied speed is a real zero and the flagged
    # share is a real zero, but the flagged distance
    # share stays unavailable because no step distance
    # was observed to take a share of.
    still = player_motion_audit([
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]}]},
        {"t": 0.5, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]}]}])
    assert still["usable_frames"] == 2
    assert still["appearances"] == 2
    assert still["speed_pairs"] == 1
    assert still["median_implied_speed_mps"] == 0.0
    assert still["max_implied_speed_mps"] == 0.0
    assert still["total_step_distance_m"] == 0.0
    assert still["flagged_jump_pairs"] == 0
    assert still["flagged_jump_share_pct"] == 0.0
    assert still["flagged_distance_m"] == 0.0
    assert still["flagged_distance_share_pct"] is None
    assert still["tracks_with_flagged_pair"] == 0
    assert still["tracks_with_flagged_share_pct"] == 0.0
    assert still["max_flagged_pairs_per_track"] == 0
    assert still["small_sample"] is True


def test_player_motion_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end. The
    # demo stores 151 frames a fifth of a second apart
    # with all 22 simulated players in every frame, so
    # 3322 appearances and 22 tracks with 150
    # consecutive pairs each, 3300 appearance pairs,
    # every one with dt 0.2, so all 3300 are speed
    # pairs and none is excluded. That is a scale check
    # on the maths, not a motion claim about real
    # footage, where detections jump, ids swap, and the
    # camera moves.
    demo = demo_result()
    assert demo["version"] == 57
    assert "player_motion_audit" in demo
    audit = demo["player_motion_audit"]
    assert audit["frames_total"] == 151
    assert audit["usable_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["frames_bad_players"] == 0
    assert audit["frames_bad_time"] == 0
    assert audit["player_entries"] == 3322
    assert audit["distinct_tracks"] == 22
    assert audit["appearances"] == 3322
    assert audit["tracks_with_speed_pairs"] == 22
    assert audit["appearance_pairs"] == 3300
    assert audit["speed_pairs"] == 3300
    assert audit["pairs_excluded_long_gap"] == 0
    assert audit["pairs_excluded_nonpositive_dt"] == 0
    assert audit["median_implied_speed_mps"] is not None
    assert audit["max_implied_speed_mps"] is not None
    assert audit["flagged_jump_pairs"] == 0
    assert audit["flagged_jump_share_pct"] == 0.0
    assert audit["tracks_with_flagged_pair"] == 0
    assert audit["max_flagged_pairs_per_track"] == 0
    assert audit["small_sample"] is False


def test_coincident_track_audit_synthetic():
    from app import coincident_track_audit, VERSION
    assert VERSION == 57
    # Synthetic only. Suppression, stitching, and merging
    # are meant to leave one stored track per player, but
    # nothing reported two different track ids stored at
    # nearly the same position in the same frame. Hand
    # check over 40 usable frames half a second apart
    # with 5 tracks in every frame, so 200 entries, 200
    # appearances, 40 pair frames, and 10 unordered pairs
    # per frame, 400 pair instances. Track 1 sits at
    # (10, 10) team 0 and track 2 at (10.4, 10) team 0,
    # so that same team pair is 0.4 m apart and close in
    # all 40 frames. Track 3 sits at (30, 20) team 1 and
    # track 4 team 0 alternates (30.1, 20) on even frames
    # and (31, 20) on odd frames, so that cross team pair
    # is 0.1 m apart, near identical, on 20 frames and
    # 1 m apart, not close, on the other 20. Track 5 at
    # (50, 50) is far from everyone. The closest pair in
    # a frame is 0.1 on even frames and 0.4 on odd frames,
    # 20 each, so the median and mean closest distance
    # are both 0.25 m and the smallest is 0.1 m. Close
    # instances are 40 plus 20, 60 of 400, 15 percent, in
    # all 40 pair frames, 100 percent. Near identical
    # instances are 20, in 20 frames, 50 percent of pair
    # frames. Two distinct pairs were ever close, the
    # most persistent was close in 40 frames, 66.7
    # percent of the 60 close instances, and 4 of 5
    # tracks were ever close, 80 percent. Same team close
    # instances are 40, cross team 20, unknown team 0.
    # Forty pair frames is not a small sample.
    frames = []
    for i in range(40):
        frames.append({
            "t": 0.5 * i,
            "players": [
                {"track": 1, "team": 0, "pos": [10.0, 10.0]},
                {"track": 2, "team": 0, "pos": [10.4, 10.0]},
                {"track": 3, "team": 1, "pos": [30.0, 20.0]},
                {"track": 4, "team": 0,
                 "pos": [31.0 if i % 2 else 30.1, 20.0]},
                {"track": 5, "team": 1, "pos": [50.0, 50.0]},
            ],
            "ball": [52.0, 34.0]})
    out = coincident_track_audit(frames)
    assert out["close_m"] == 0.5
    assert out["near_identical_m"] == 0.1
    assert out["frames_total"] == 40
    assert out["usable_frames"] == 40
    assert out["unusable_frames_excluded"] == 0
    assert out["frames_bad_players"] == 0
    assert out["frames_bad_time"] == 0
    assert out["player_entries"] == 200
    assert out["invalid_track_entries"] == 0
    assert out["invalid_position_entries"] == 0
    assert out["unknown_team_entries"] == 0
    assert out["duplicate_track_entries"] == 0
    assert out["frames_with_duplicate_track"] == 0
    assert out["distinct_tracks"] == 5
    assert out["appearances"] == 200
    assert out["pair_frames"] == 40
    assert out["frames_without_pair"] == 0
    assert out["pair_instances"] == 400
    assert out["median_closest_pair_distance_m"] == 0.25
    assert out["mean_closest_pair_distance_m"] == 0.25
    assert out["min_closest_pair_distance_m"] == 0.1
    assert out["close_pair_instances"] == 60
    assert out["close_share_of_pair_instances_pct"] == 15.0
    assert out["frames_with_close_pair"] == 40
    assert out["frames_with_close_pair_share_pct"] == 100.0
    assert out["near_identical_pair_instances"] == 20
    assert out["frames_with_near_identical_pair"] == 20
    assert out["frames_with_near_identical_share_pct"] == 50.0
    assert out["distinct_close_pairs"] == 2
    assert out["max_close_frames_per_pair"] == 40
    assert out["most_frequent_close_pair_share_pct"] == 66.7
    assert out["tracks_ever_close"] == 4
    assert out["tracks_ever_close_share_pct"] == 80.0
    assert out["close_same_team_instances"] == 40
    assert out["close_cross_team_instances"] == 20
    assert out["close_unknown_team_instances"] == 0
    assert out["small_sample"] is False
    assert "does not prove" in out["note"]
    assert "exactly 0.5" in out["note"]
    assert "duplicate detection" in out["note"]
    assert "small sample" in out["note"]


def test_coincident_track_audit_edges():
    from app import coincident_track_audit
    # Exclusions are counted, never guessed. Six stored
    # frames: a non dict entry, a frame whose players
    # value is a string, and a frame with a usable
    # players list but an unusable t value are excluded
    # by cause. At t 0 track 1 team 0 is at (10, 10)
    # with a duplicate entry at the same spot that adds
    # an entry but no appearance and no self pair, one
    # entry has no track id, one has an unusable
    # position, and track 3 with an unknown team is at
    # (10.5, 10), exactly 0.5 m away, so that pair is
    # close and unknown team. At t 0.5 tracks 1 and 3
    # are 10 m apart, not close. At t 1.0 only track 1
    # is stored, so that usable frame has no pair. So 6
    # entries, 5 appearances, 2 pair frames, 1 frame
    # without a pair, and 2 pair instances with closest
    # distances 0.5 and 10: median and mean 5.25 m,
    # smallest 0.5 m. One close instance of 2 is 50
    # percent, in 1 of 2 pair frames, 50 percent, with
    # no near identical instance. One distinct close
    # pair, close in 1 frame, 100 percent of close
    # instances, and both tracks ever close, 100
    # percent. Unusable threshold values fall back to
    # 0.5 and 0.1. Two pair frames is a small sample.
    messy = coincident_track_audit([
        "not a frame",
        {"t": 0.0, "players": "bad"},
        {"t": "soon", "players": []},
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": None, "team": 0, "pos": [12, 10]},
            {"track": 2, "team": 0, "pos": ["x", 10]},
            {"track": 3, "team": 9, "pos": [10.5, 10]}]},
        {"t": 0.5, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 3, "team": 9, "pos": [20, 10]}]},
        {"t": 1.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]}]},
    ], close_m=float("nan"), near_identical_m=-1)
    assert messy["close_m"] == 0.5
    assert messy["near_identical_m"] == 0.1
    assert messy["frames_total"] == 6
    assert messy["usable_frames"] == 3
    assert messy["unusable_frames_excluded"] == 3
    assert messy["frames_bad_players"] == 1
    assert messy["frames_bad_time"] == 1
    assert messy["player_entries"] == 6
    assert messy["invalid_track_entries"] == 1
    assert messy["invalid_position_entries"] == 1
    assert messy["unknown_team_entries"] == 2
    assert messy["duplicate_track_entries"] == 1
    assert messy["frames_with_duplicate_track"] == 1
    assert messy["distinct_tracks"] == 2
    assert messy["appearances"] == 5
    assert messy["pair_frames"] == 2
    assert messy["frames_without_pair"] == 1
    assert messy["pair_instances"] == 2
    assert messy["median_closest_pair_distance_m"] == 5.25
    assert messy["mean_closest_pair_distance_m"] == 5.25
    assert messy["min_closest_pair_distance_m"] == 0.5
    assert messy["close_pair_instances"] == 1
    assert messy["close_share_of_pair_instances_pct"] == 50.0
    assert messy["frames_with_close_pair"] == 1
    assert messy["frames_with_close_pair_share_pct"] == 50.0
    assert messy["near_identical_pair_instances"] == 0
    assert messy["frames_with_near_identical_pair"] == 0
    assert messy["frames_with_near_identical_share_pct"] == 0.0
    assert messy["distinct_close_pairs"] == 1
    assert messy["max_close_frames_per_pair"] == 1
    assert messy["most_frequent_close_pair_share_pct"] == 100.0
    assert messy["tracks_ever_close"] == 2
    assert messy["tracks_ever_close_share_pct"] == 100.0
    assert messy["close_same_team_instances"] == 0
    assert messy["close_cross_team_instances"] == 0
    assert messy["close_unknown_team_instances"] == 1
    assert messy["small_sample"] is True


def test_coincident_track_audit_empty():
    from app import coincident_track_audit
    # No frames, and input that is not a list or tuple
    # at all, invent no audit number and never raise.
    for empty in (coincident_track_audit([]),
                  coincident_track_audit(None),
                  coincident_track_audit(123),
                  coincident_track_audit("not frames")):
        assert empty["frames_total"] == 0
        assert empty["usable_frames"] == 0
        assert empty["unusable_frames_excluded"] == 0
        assert empty["player_entries"] == 0
        assert empty["distinct_tracks"] == 0
        assert empty["appearances"] == 0
        assert empty["pair_frames"] == 0
        assert empty["pair_instances"] == 0
        assert empty["median_closest_pair_distance_m"] is None
        assert empty["mean_closest_pair_distance_m"] is None
        assert empty["min_closest_pair_distance_m"] is None
        assert empty["close_pair_instances"] == 0
        assert empty["close_share_of_pair_instances_pct"] is None
        assert empty["frames_with_close_pair_share_pct"] is None
        assert empty["distinct_close_pairs"] == 0
        assert empty["max_close_frames_per_pair"] is None
        assert empty["most_frequent_close_pair_share_pct"] is None
        assert empty["tracks_ever_close_share_pct"] is None
        assert empty["small_sample"] is True
    # Frames that are all unusable are counted as
    # excluded by cause and form no pair.
    no_usable = coincident_track_audit(
        [{"t": 0.0},
         {"players": []},
         42])
    assert no_usable["frames_total"] == 3
    assert no_usable["usable_frames"] == 0
    assert no_usable["unusable_frames_excluded"] == 3
    assert no_usable["frames_bad_players"] == 1
    assert no_usable["frames_bad_time"] == 1
    assert no_usable["pair_frames"] == 0
    # Two tracks 10 m apart in one frame: the closest
    # distance is a real 10 m and the close shares are
    # real zeros, but the most frequent close pair share
    # stays unavailable because no close instance was
    # observed to take a share of.
    far = coincident_track_audit([
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 2, "team": 1, "pos": [20, 10]}]}])
    assert far["usable_frames"] == 1
    assert far["appearances"] == 2
    assert far["pair_frames"] == 1
    assert far["pair_instances"] == 1
    assert far["median_closest_pair_distance_m"] == 10.0
    assert far["min_closest_pair_distance_m"] == 10.0
    assert far["close_pair_instances"] == 0
    assert far["close_share_of_pair_instances_pct"] == 0.0
    assert far["frames_with_close_pair_share_pct"] == 0.0
    assert far["distinct_close_pairs"] == 0
    assert far["max_close_frames_per_pair"] == 0
    assert far["most_frequent_close_pair_share_pct"] is None
    assert far["tracks_ever_close"] == 0
    assert far["tracks_ever_close_share_pct"] == 0.0
    assert far["small_sample"] is True


def test_coincident_track_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end. The
    # demo stores 151 frames with all 22 simulated
    # players in every frame, so 3322 appearances, 151
    # pair frames, and 231 unordered pairs per frame,
    # 34881 pair instances. Simulated home positions are
    # spread across the pitch, so no pair is ever close.
    # That is a scale check on the maths, not a
    # duplication claim about real footage, where players
    # contest the ball shoulder to shoulder and
    # detections can double up on one player.
    demo = demo_result()
    assert demo["version"] == 57
    assert "coincident_track_audit" in demo
    audit = demo["coincident_track_audit"]
    assert audit["frames_total"] == 151
    assert audit["usable_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["frames_bad_players"] == 0
    assert audit["frames_bad_time"] == 0
    assert audit["player_entries"] == 3322
    assert audit["distinct_tracks"] == 22
    assert audit["appearances"] == 3322
    assert audit["pair_frames"] == 151
    assert audit["frames_without_pair"] == 0
    assert audit["pair_instances"] == 34881
    assert audit["median_closest_pair_distance_m"] is not None
    assert audit["min_closest_pair_distance_m"] is not None
    assert audit["close_pair_instances"] == 0
    assert audit["close_share_of_pair_instances_pct"] == 0.0
    assert audit["frames_with_close_pair"] == 0
    assert audit["near_identical_pair_instances"] == 0
    assert audit["distinct_close_pairs"] == 0
    assert audit["max_close_frames_per_pair"] == 0
    assert audit["most_frequent_close_pair_share_pct"] is None
    assert audit["tracks_ever_close"] == 0
    assert audit["small_sample"] is False


def test_frozen_position_audit():
    from app import frozen_position_audit
    # Synthetic, hand checked. 40 frames half a second
    # apart, 4 tracks each, so 160 appearances and 39
    # step pairs per track, 156 step pairs. Track 1 sits
    # at (10, 10): 39 frozen steps, all exact zero, one
    # run of 39 steps lasting 19.5 s. Track 2 moves
    # 0.5 m each frame: no frozen step. Track 3 sits at
    # (50, 50) for the first 5 frames, 4 exact zero
    # frozen steps, one run lasting exactly 2.0 s, which
    # counts as long, then moves 1 m each frame. Track 4
    # creeps exactly 0.01 m each frame, which counts as
    # frozen but never exact zero: 39 frozen steps, one
    # run of 19.5 s. Frozen steps are 39 plus 4 plus 39,
    # 82 of 156, 52.6 percent. Exact zero steps are 43,
    # 27.6 percent of step pairs and 52.4 percent of
    # frozen steps. Frozen time is 82 half seconds,
    # 41.0 s of 78.0 s step time, 52.6 percent. Three
    # runs last 19.5, 2.0, and 19.5 s: median 19.5,
    # mean 13.67, longest 19.5 over 39 steps, all 3
    # long. Three of 4 tracks have a frozen step and a
    # long run, 75 percent, and the most frozen steps
    # on one track is 39.
    frames = []
    for i in range(40):
        frames.append({"t": i * 0.5, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 2, "team": 0,
             "pos": [20 + 0.5 * i, 20]},
            {"track": 3, "team": 1,
             "pos": [50, 50] if i <= 4
             else [50 + (i - 4), 50]},
            {"track": 4, "team": 1,
             "pos": [70 + 0.01 * i, 60]}]})
    out = frozen_position_audit(frames)
    assert out["frozen_step_m"] == 0.01
    assert out["max_pair_gap_s"] == 1.0
    assert out["long_run_s"] == 2.0
    assert out["frames_total"] == 40
    assert out["usable_frames"] == 40
    assert out["unusable_frames_excluded"] == 0
    assert out["frames_bad_players"] == 0
    assert out["frames_bad_time"] == 0
    assert out["player_entries"] == 160
    assert out["invalid_track_entries"] == 0
    assert out["invalid_position_entries"] == 0
    assert out["unknown_team_entries"] == 0
    assert out["duplicate_track_entries"] == 0
    assert out["frames_with_duplicate_track"] == 0
    assert out["distinct_tracks"] == 4
    assert out["appearances"] == 160
    assert out["tracks_with_step_pairs"] == 4
    assert out["appearance_pairs"] == 156
    assert out["step_pairs"] == 156
    assert out["pairs_excluded_long_gap"] == 0
    assert out["pairs_excluded_nonpositive_dt"] == 0
    assert out["frozen_step_pairs"] == 82
    assert out["frozen_share_of_step_pairs_pct"] == 52.6
    assert out["exact_zero_step_pairs"] == 43
    assert out["exact_zero_share_of_step_pairs_pct"] == 27.6
    assert out["exact_zero_share_of_frozen_pct"] == 52.4
    assert out["frozen_time_s"] == 41.0
    assert out["step_time_s"] == 78.0
    assert out["frozen_time_share_pct"] == 52.6
    assert out["frozen_runs"] == 3
    assert out["median_run_duration_s"] == 19.5
    assert out["mean_run_duration_s"] == 13.67
    assert out["max_run_duration_s"] == 19.5
    assert out["max_run_steps"] == 39
    assert out["long_runs"] == 3
    assert out["long_run_share_of_runs_pct"] == 100.0
    assert out["tracks_with_frozen_step"] == 3
    assert out["tracks_with_frozen_share_pct"] == 75.0
    assert out["tracks_with_long_run"] == 3
    assert out["tracks_with_long_run_share_pct"] == 75.0
    assert out["max_frozen_steps_per_track"] == 39
    assert out["small_sample"] is False
    assert "does not prove" in out["note"]
    assert "exactly 0.01" in out["note"]
    assert "stale detection" in out["note"]
    assert "small sample" in out["note"]


def test_frozen_position_audit_edges():
    from app import frozen_position_audit
    # Exclusions are counted, never guessed. Eight stored
    # frames: a non dict entry, a frame whose players
    # value is a string, and a frame with a usable
    # players list but an unusable t value are excluded
    # by cause. At t 0 track 1 is at (10, 10) with a
    # duplicate entry that adds an entry but no
    # appearance, one entry has no track id, one has an
    # unusable position, and track 3 with an unknown
    # team is at (20, 20). At t 0.5 track 1 is frozen
    # exact zero and track 3 moves 1 m. At t 2.0 both
    # pairs span 1.5 s, over the gap, excluded and
    # breaking runs. A second t 2.0 frame gives both
    # tracks a nonpositive time step, excluded. At t 3.0
    # both pairs span exactly 1.0 s, which counts:
    # track 1 creeps exactly 0.01 m, frozen but not
    # exact zero, and track 3 is frozen exact zero. So
    # 11 entries, 10 appearances, 8 appearance pairs, 4
    # step pairs, 2 long gap and 2 nonpositive pairs.
    # Frozen steps are 3 of 4, 75 percent, exact zero 2,
    # 50 percent of step pairs and 66.7 percent of
    # frozen steps. Frozen time is 0.5 plus 1 plus 1,
    # 2.5 s of 3.0 s step time, 83.3 percent. Three
    # runs last 0.5, 1.0, and 1.0 s: median 1.0, mean
    # 0.83, longest 1.0 over 1 step, none long. Both
    # tracks have a frozen step, neither a long run,
    # and the most frozen steps on one track is 2.
    # Unusable threshold values fall back to 0.01, 1.0,
    # and 2.0. Four step pairs is a small sample.
    messy = frozen_position_audit([
        "not a frame",
        {"t": 0.0, "players": "bad"},
        {"t": "soon", "players": []},
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": None, "team": 0, "pos": [12, 10]},
            {"track": 2, "team": 0, "pos": ["x", 10]},
            {"track": 3, "team": 9, "pos": [20, 20]}]},
        {"t": 0.5, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 3, "team": 9, "pos": [20, 21]}]},
        {"t": 2.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 3, "team": 9, "pos": [20, 21]}]},
        {"t": 2.0, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]},
            {"track": 3, "team": 9, "pos": [20, 21]}]},
        {"t": 3.0, "players": [
            {"track": 1, "team": 0, "pos": [11.01, 10]},
            {"track": 3, "team": 9, "pos": [20, 21]}]},
    ], frozen_step_m=float("nan"), max_pair_gap_s=0,
        long_run_s=-1)
    assert messy["frozen_step_m"] == 0.01
    assert messy["max_pair_gap_s"] == 1.0
    assert messy["long_run_s"] == 2.0
    assert messy["frames_total"] == 8
    assert messy["usable_frames"] == 5
    assert messy["unusable_frames_excluded"] == 3
    assert messy["frames_bad_players"] == 1
    assert messy["frames_bad_time"] == 1
    assert messy["player_entries"] == 11
    assert messy["invalid_track_entries"] == 1
    assert messy["invalid_position_entries"] == 1
    assert messy["unknown_team_entries"] == 5
    assert messy["duplicate_track_entries"] == 1
    assert messy["frames_with_duplicate_track"] == 1
    assert messy["distinct_tracks"] == 2
    assert messy["appearances"] == 10
    assert messy["tracks_with_step_pairs"] == 2
    assert messy["appearance_pairs"] == 8
    assert messy["step_pairs"] == 4
    assert messy["pairs_excluded_long_gap"] == 2
    assert messy["pairs_excluded_nonpositive_dt"] == 2
    assert messy["frozen_step_pairs"] == 3
    assert messy["frozen_share_of_step_pairs_pct"] == 75.0
    assert messy["exact_zero_step_pairs"] == 2
    assert messy["exact_zero_share_of_step_pairs_pct"] == 50.0
    assert messy["exact_zero_share_of_frozen_pct"] == 66.7
    assert messy["frozen_time_s"] == 2.5
    assert messy["step_time_s"] == 3.0
    assert messy["frozen_time_share_pct"] == 83.3
    assert messy["frozen_runs"] == 3
    assert messy["median_run_duration_s"] == 1.0
    assert messy["mean_run_duration_s"] == 0.83
    assert messy["max_run_duration_s"] == 1.0
    assert messy["max_run_steps"] == 1
    assert messy["long_runs"] == 0
    assert messy["long_run_share_of_runs_pct"] == 0.0
    assert messy["tracks_with_frozen_step"] == 2
    assert messy["tracks_with_frozen_share_pct"] == 100.0
    assert messy["tracks_with_long_run"] == 0
    assert messy["tracks_with_long_run_share_pct"] == 0.0
    assert messy["max_frozen_steps_per_track"] == 2
    assert messy["small_sample"] is True


def test_frozen_position_audit_empty():
    from app import frozen_position_audit
    # No frames, and input that is not a list or tuple
    # at all, invent no audit number and never raise.
    for empty in (frozen_position_audit([]),
                  frozen_position_audit(None),
                  frozen_position_audit(123),
                  frozen_position_audit("not frames")):
        assert empty["frames_total"] == 0
        assert empty["usable_frames"] == 0
        assert empty["unusable_frames_excluded"] == 0
        assert empty["player_entries"] == 0
        assert empty["distinct_tracks"] == 0
        assert empty["appearances"] == 0
        assert empty["step_pairs"] == 0
        assert empty["frozen_step_pairs"] == 0
        assert empty["frozen_share_of_step_pairs_pct"] is None
        assert empty["exact_zero_share_of_frozen_pct"] is None
        assert empty["frozen_time_s"] is None
        assert empty["step_time_s"] is None
        assert empty["frozen_time_share_pct"] is None
        assert empty["frozen_runs"] == 0
        assert empty["median_run_duration_s"] is None
        assert empty["max_run_duration_s"] is None
        assert empty["max_run_steps"] is None
        assert empty["long_run_share_of_runs_pct"] is None
        assert empty["tracks_with_frozen_share_pct"] is None
        assert empty["max_frozen_steps_per_track"] is None
        assert empty["small_sample"] is True
    # Frames that are all unusable are counted as
    # excluded by cause and form no step pair.
    no_usable = frozen_position_audit(
        [{"t": 0.0},
         {"players": []},
         42])
    assert no_usable["frames_total"] == 3
    assert no_usable["usable_frames"] == 0
    assert no_usable["unusable_frames_excluded"] == 3
    assert no_usable["frames_bad_players"] == 1
    assert no_usable["frames_bad_time"] == 1
    assert no_usable["step_pairs"] == 0
    # One track moving 10 m in half a second: the frozen
    # share and frozen time are real zeros, but the run
    # stats and exact zero share of frozen stay
    # unavailable because no frozen step was observed.
    moving = frozen_position_audit([
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]}]},
        {"t": 0.5, "players": [
            {"track": 1, "team": 0, "pos": [20, 10]}]}])
    assert moving["usable_frames"] == 2
    assert moving["appearances"] == 2
    assert moving["step_pairs"] == 1
    assert moving["frozen_step_pairs"] == 0
    assert moving["frozen_share_of_step_pairs_pct"] == 0.0
    assert moving["exact_zero_step_pairs"] == 0
    assert moving["exact_zero_share_of_frozen_pct"] is None
    assert moving["frozen_time_s"] == 0.0
    assert moving["step_time_s"] == 0.5
    assert moving["frozen_time_share_pct"] == 0.0
    assert moving["frozen_runs"] == 0
    assert moving["median_run_duration_s"] is None
    assert moving["max_run_steps"] is None
    assert moving["long_runs"] == 0
    assert moving["long_run_share_of_runs_pct"] is None
    assert moving["tracks_with_frozen_step"] == 0
    assert moving["tracks_with_frozen_share_pct"] == 0.0
    assert moving["max_frozen_steps_per_track"] == 0
    assert moving["small_sample"] is True


def test_frozen_position_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end. The
    # demo stores 151 frames with all 22 simulated
    # players in every frame, so 3322 appearances and
    # 150 step pairs per track, 3300 step pairs over
    # 660.0 s of step time. Simulated positions carry
    # unrounded noise, unlike cleaned real track
    # positions stored at centimetre rounding, so no
    # step lands within a centimetre and no run forms.
    # That is a scale check on the maths, not a stale
    # detection claim about real footage, where a
    # standing player can honestly repeat a rounded
    # position and a coasted track can sit frozen.
    demo = demo_result()
    assert demo["version"] == 57
    assert "frozen_position_audit" in demo
    audit = demo["frozen_position_audit"]
    assert audit["frames_total"] == 151
    assert audit["usable_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["frames_bad_players"] == 0
    assert audit["frames_bad_time"] == 0
    assert audit["player_entries"] == 3322
    assert audit["distinct_tracks"] == 22
    assert audit["appearances"] == 3322
    assert audit["tracks_with_step_pairs"] == 22
    assert audit["appearance_pairs"] == 3300
    assert audit["step_pairs"] == 3300
    assert audit["pairs_excluded_long_gap"] == 0
    assert audit["pairs_excluded_nonpositive_dt"] == 0
    assert audit["frozen_step_pairs"] == 0
    assert audit["frozen_share_of_step_pairs_pct"] == 0.0
    assert audit["exact_zero_step_pairs"] == 0
    assert audit["exact_zero_share_of_frozen_pct"] is None
    assert audit["frozen_time_s"] == 0.0
    assert audit["step_time_s"] == 660.0
    assert audit["frozen_time_share_pct"] == 0.0
    assert audit["frozen_runs"] == 0
    assert audit["median_run_duration_s"] is None
    assert audit["max_run_duration_s"] is None
    assert audit["max_run_steps"] is None
    assert audit["long_runs"] == 0
    assert audit["long_run_share_of_runs_pct"] is None
    assert audit["tracks_with_frozen_step"] == 0
    assert audit["tracks_with_long_run"] == 0
    assert audit["max_frozen_steps_per_track"] == 0
    assert audit["small_sample"] is False


def test_direction_reversal_audit():
    import math
    from app import direction_reversal_audit
    # Synthetic, hand checked. 40 frames half a second
    # apart, 4 tracks each, so 160 appearances, 156 step
    # pairs, and 38 turn candidates per track, 152 in
    # all. Track 1 bounces between (10, 10) and (11, 10):
    # 39 steps of 1 m alternating east and west, so all
    # 38 turns are eligible reversals at 180 degrees, one
    # run of 38 turns lasting 19.5 s, a zigzag run.
    # Track 2 runs straight east in steps of exactly
    # 0.5 m, which counts as eligible: 38 turns at 0
    # degrees, no reversal. Track 3 runs east in 1 m
    # steps except one step at 150 degrees from east, so
    # its 38 turns are 36 at 0 degrees and 2 at exactly
    # 150 degrees, which does not count as a reversal
    # because the gate is strictly above 150. Track 4
    # bounces in 0.1 m steps, under the 0.5 m floor, so
    # all 38 of its turns are excluded for a short step
    # and given no angle even though the heading flips.
    # Eligible turns are 114, reversals 38 of 114, 33.3
    # percent. Heading changes are 74 at 0, 2 at 150,
    # and 38 at 180 degrees: median 0.0, mean 62.6,
    # largest 180.0. One run lasts 19.5 s over 38 turns
    # and is a zigzag run. One of 3 tracks with eligible
    # turns has a reversal and a zigzag run, 33.3
    # percent, and the most reversals on one track is
    # 38.
    pos3 = [(30.0, 30.0)]
    for i in range(39):
        x, y = pos3[-1]
        if i == 19:
            pos3.append(
                (x + math.cos(math.radians(150)),
                 y + math.sin(math.radians(150))))
        else:
            pos3.append((x + 1.0, y))
    frames = []
    for i in range(40):
        frames.append({"t": i * 0.5, "players": [
            {"track": 1, "team": 0,
             "pos": [10 + (i % 2), 10]},
            {"track": 2, "team": 0,
             "pos": [20 + 0.5 * i, 20]},
            {"track": 3, "team": 1,
             "pos": list(pos3[i])},
            {"track": 4, "team": 1,
             "pos": [70 + 0.1 * (i % 2), 60]}]})
    out = direction_reversal_audit(frames)
    assert out["reversal_angle_deg"] == 150.0
    assert out["min_step_m"] == 0.5
    assert out["max_pair_gap_s"] == 1.0
    assert out["frames_total"] == 40
    assert out["usable_frames"] == 40
    assert out["unusable_frames_excluded"] == 0
    assert out["frames_bad_players"] == 0
    assert out["frames_bad_time"] == 0
    assert out["player_entries"] == 160
    assert out["invalid_track_entries"] == 0
    assert out["invalid_position_entries"] == 0
    assert out["unknown_team_entries"] == 0
    assert out["duplicate_track_entries"] == 0
    assert out["frames_with_duplicate_track"] == 0
    assert out["distinct_tracks"] == 4
    assert out["appearances"] == 160
    assert out["tracks_with_step_pairs"] == 4
    assert out["appearance_pairs"] == 156
    assert out["step_pairs"] == 156
    assert out["pairs_excluded_long_gap"] == 0
    assert out["pairs_excluded_nonpositive_dt"] == 0
    assert out["turn_candidates"] == 152
    assert out["eligible_turns"] == 114
    assert out["turns_excluded_short_step"] == 38
    assert out["turns_excluded_invalid_step"] == 0
    assert out["reversal_turns"] == 38
    assert out["reversal_share_of_eligible_pct"] == 33.3
    assert out["median_heading_change_deg"] == 0.0
    assert out["mean_heading_change_deg"] == 62.6
    assert out["max_heading_change_deg"] == 180.0
    assert out["reversal_runs"] == 1
    assert out["median_run_duration_s"] == 19.5
    assert out["mean_run_duration_s"] == 19.5
    assert out["max_run_duration_s"] == 19.5
    assert out["max_run_turns"] == 38
    assert out["zigzag_runs"] == 1
    assert out["zigzag_share_of_runs_pct"] == 100.0
    assert out["tracks_with_eligible_turns"] == 3
    assert out["tracks_with_reversal"] == 1
    assert out["tracks_with_reversal_share_pct"] == 33.3
    assert out["tracks_with_zigzag_run"] == 1
    assert out["tracks_with_zigzag_share_pct"] == 33.3
    assert out["max_reversals_per_track"] == 38
    assert out["small_sample"] is False
    assert "does not prove" in out["note"]
    assert "exactly 150" in out["note"]
    assert "identity swap" in out["note"]
    assert "small sample" in out["note"]


def test_direction_reversal_audit_edges():
    from app import direction_reversal_audit
    # Exclusions are counted, never guessed. Ten stored
    # frames: a non dict entry, a frame whose players
    # value is a string, and a frame with a usable
    # players list but an unusable t value are excluded
    # by cause. At t 0 track 1 is at (10, 10) with a
    # duplicate entry that adds an entry but no
    # appearance, one entry has no track id, one has an
    # unusable position, and track 3 with an unknown
    # team is at (20, 20). Track 1 then steps east 1 m,
    # has a 1.5 s long gap pair and a nonpositive time
    # step pair, both excluded, then steps west 1 m over
    # exactly 1.0 s, which counts, east 1 m, and west
    # 1 m: the last two turns are eligible reversals at
    # 180 degrees in one run of 2 turns lasting 2.0 s,
    # not a zigzag run. Track 3 steps 0.1 m, has the
    # same long gap and nonpositive pairs, then steps
    # east 1 m, 0.1 m, and east 1 m, so its last two
    # turns are excluded for a short step. So 15
    # entries, 14 appearances, 12 appearance pairs, 8
    # step pairs, 2 long gap and 2 nonpositive pairs,
    # 10 turn candidates, 2 eligible, 2 excluded for a
    # short step, and 6 touching an excluded pair.
    # Reversals are 2 of 2 eligible turns, 100 percent,
    # heading change median, mean, and largest 180.0.
    # One of 1 track with eligible turns has a reversal,
    # none has a zigzag run, and the most reversals on
    # one track is 2. Unusable threshold, step floor,
    # and gap values fall back to 150.0, 0.5, and 1.0.
    # Two eligible turns is a small sample.
    messy = direction_reversal_audit([
        "not a frame",
        {"t": 0.0, "players": "bad"},
        {"t": "soon", "players": []},
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": None, "team": 0, "pos": [12, 10]},
            {"track": 2, "team": 0, "pos": ["x", 10]},
            {"track": 3, "team": 9, "pos": [20, 20]}]},
        {"t": 0.5, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]},
            {"track": 3, "team": 9, "pos": [20, 20.1]}]},
        {"t": 2.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 3, "team": 9, "pos": [21, 20.1]}]},
        {"t": 2.0, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]},
            {"track": 3, "team": 9, "pos": [21, 20.1]}]},
        {"t": 3.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 3, "team": 9, "pos": [22, 20.1]}]},
        {"t": 3.5, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]},
            {"track": 3, "team": 9, "pos": [22.1, 20.1]}]},
        {"t": 4.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 3, "team": 9, "pos": [23.1, 20.1]}]},
    ], reversal_angle_deg=float("nan"), min_step_m=0,
        max_pair_gap_s=0)
    assert messy["reversal_angle_deg"] == 150.0
    assert messy["min_step_m"] == 0.5
    assert messy["max_pair_gap_s"] == 1.0
    assert messy["frames_total"] == 10
    assert messy["usable_frames"] == 7
    assert messy["unusable_frames_excluded"] == 3
    assert messy["frames_bad_players"] == 1
    assert messy["frames_bad_time"] == 1
    assert messy["player_entries"] == 15
    assert messy["invalid_track_entries"] == 1
    assert messy["invalid_position_entries"] == 1
    assert messy["unknown_team_entries"] == 7
    assert messy["duplicate_track_entries"] == 1
    assert messy["frames_with_duplicate_track"] == 1
    assert messy["distinct_tracks"] == 2
    assert messy["appearances"] == 14
    assert messy["tracks_with_step_pairs"] == 2
    assert messy["appearance_pairs"] == 12
    assert messy["step_pairs"] == 8
    assert messy["pairs_excluded_long_gap"] == 2
    assert messy["pairs_excluded_nonpositive_dt"] == 2
    assert messy["turn_candidates"] == 10
    assert messy["eligible_turns"] == 2
    assert messy["turns_excluded_short_step"] == 2
    assert messy["turns_excluded_invalid_step"] == 6
    assert messy["reversal_turns"] == 2
    assert messy["reversal_share_of_eligible_pct"] == 100.0
    assert messy["median_heading_change_deg"] == 180.0
    assert messy["mean_heading_change_deg"] == 180.0
    assert messy["max_heading_change_deg"] == 180.0
    assert messy["reversal_runs"] == 1
    assert messy["median_run_duration_s"] == 2.0
    assert messy["mean_run_duration_s"] == 2.0
    assert messy["max_run_duration_s"] == 2.0
    assert messy["max_run_turns"] == 2
    assert messy["zigzag_runs"] == 0
    assert messy["zigzag_share_of_runs_pct"] == 0.0
    assert messy["tracks_with_eligible_turns"] == 1
    assert messy["tracks_with_reversal"] == 1
    assert messy["tracks_with_reversal_share_pct"] == 100.0
    assert messy["tracks_with_zigzag_run"] == 0
    assert messy["tracks_with_zigzag_share_pct"] == 0.0
    assert messy["max_reversals_per_track"] == 2
    assert messy["small_sample"] is True


def test_direction_reversal_audit_empty():
    from app import direction_reversal_audit
    # No frames, and input that is not a list or tuple
    # at all, invent no audit number and never raise.
    for empty in (direction_reversal_audit([]),
                  direction_reversal_audit(None),
                  direction_reversal_audit(123),
                  direction_reversal_audit("not frames")):
        assert empty["frames_total"] == 0
        assert empty["usable_frames"] == 0
        assert empty["unusable_frames_excluded"] == 0
        assert empty["player_entries"] == 0
        assert empty["distinct_tracks"] == 0
        assert empty["appearances"] == 0
        assert empty["step_pairs"] == 0
        assert empty["turn_candidates"] == 0
        assert empty["eligible_turns"] == 0
        assert empty["reversal_turns"] == 0
        assert empty["reversal_share_of_eligible_pct"] is None
        assert empty["median_heading_change_deg"] is None
        assert empty["mean_heading_change_deg"] is None
        assert empty["max_heading_change_deg"] is None
        assert empty["reversal_runs"] == 0
        assert empty["median_run_duration_s"] is None
        assert empty["max_run_duration_s"] is None
        assert empty["max_run_turns"] is None
        assert empty["zigzag_runs"] == 0
        assert empty["zigzag_share_of_runs_pct"] is None
        assert empty["tracks_with_reversal_share_pct"] is None
        assert empty["max_reversals_per_track"] is None
        assert empty["small_sample"] is True
    # Frames that are all unusable are counted as
    # excluded by cause and form no turn candidate.
    no_usable = direction_reversal_audit(
        [{"t": 0.0},
         {"players": []},
         42])
    assert no_usable["frames_total"] == 3
    assert no_usable["usable_frames"] == 0
    assert no_usable["unusable_frames_excluded"] == 3
    assert no_usable["frames_bad_players"] == 1
    assert no_usable["frames_bad_time"] == 1
    assert no_usable["turn_candidates"] == 0
    # One track running straight east in 1 m steps: the
    # reversal share and heading change are real zeros,
    # but the run stats and zigzag share stay
    # unavailable because no reversal was observed.
    straight = direction_reversal_audit([
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]}]},
        {"t": 0.5, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]}]},
        {"t": 1.0, "players": [
            {"track": 1, "team": 0, "pos": [12, 10]}]}])
    assert straight["usable_frames"] == 3
    assert straight["appearances"] == 3
    assert straight["step_pairs"] == 2
    assert straight["turn_candidates"] == 1
    assert straight["eligible_turns"] == 1
    assert straight["reversal_turns"] == 0
    assert straight["reversal_share_of_eligible_pct"] == 0.0
    assert straight["median_heading_change_deg"] == 0.0
    assert straight["max_heading_change_deg"] == 0.0
    assert straight["reversal_runs"] == 0
    assert straight["median_run_duration_s"] is None
    assert straight["max_run_turns"] is None
    assert straight["zigzag_runs"] == 0
    assert straight["zigzag_share_of_runs_pct"] is None
    assert straight["tracks_with_reversal"] == 0
    assert straight["tracks_with_reversal_share_pct"] == 0.0
    assert straight["max_reversals_per_track"] == 0
    assert straight["small_sample"] is True


def test_direction_reversal_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end. The
    # demo stores 151 frames with all 22 simulated
    # players in every frame, so 3322 appearances, 3300
    # step pairs, and 149 turn candidates per track,
    # 3278 in all. Simulated positions are a home spot
    # plus a ball pull plus fresh gaussian noise redrawn
    # every sample, so stored steps are noise dominated
    # and headings swing widely: 1348 turns clear the
    # 0.5 m step floor on both steps, 1930 are excluded
    # for a short step, and 563 of the eligible turns,
    # 41.8 percent, reverse above 150 degrees, with
    # median heading change 142.8 degrees. That high
    # share is the expected fingerprint of redrawn
    # noise, a scale check on the maths, not an identity
    # swap claim about real footage, where a real sharp
    # turn can also reverse heading.
    demo = demo_result()
    assert demo["version"] == 57
    assert "direction_reversal_audit" in demo
    audit = demo["direction_reversal_audit"]
    assert audit["frames_total"] == 151
    assert audit["usable_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["frames_bad_players"] == 0
    assert audit["frames_bad_time"] == 0
    assert audit["player_entries"] == 3322
    assert audit["distinct_tracks"] == 22
    assert audit["appearances"] == 3322
    assert audit["tracks_with_step_pairs"] == 22
    assert audit["appearance_pairs"] == 3300
    assert audit["step_pairs"] == 3300
    assert audit["pairs_excluded_long_gap"] == 0
    assert audit["pairs_excluded_nonpositive_dt"] == 0
    assert audit["turn_candidates"] == 3278
    assert audit["eligible_turns"] == 1348
    assert audit["turns_excluded_short_step"] == 1930
    assert audit["turns_excluded_invalid_step"] == 0
    assert audit["reversal_turns"] == 573
    assert audit["reversal_share_of_eligible_pct"] == 41.8
    assert audit["median_heading_change_deg"] == 142.8
    assert audit["mean_heading_change_deg"] == 130.6
    assert audit["max_heading_change_deg"] == 180.0
    assert audit["reversal_runs"] == 399
    assert audit["median_run_duration_s"] == 0.4
    assert audit["mean_run_duration_s"] == 0.48
    assert audit["max_run_duration_s"] == 1.4
    assert audit["max_run_turns"] == 6
    assert audit["zigzag_runs"] == 30
    assert audit["zigzag_share_of_runs_pct"] == 7.5
    assert audit["tracks_with_eligible_turns"] == 22
    assert audit["tracks_with_reversal"] == 22
    assert audit["tracks_with_reversal_share_pct"] == 100.0
    assert audit["tracks_with_zigzag_run"] == 18
    assert audit["tracks_with_zigzag_share_pct"] == 81.8
    assert audit["max_reversals_per_track"] == 35
    assert audit["small_sample"] is False


def test_player_acceleration_audit():
    from app import player_acceleration_audit
    # Synthetic hand check. 40 usable frames half a
    # second apart carry 4 tracks each, so 160
    # appearances, 156 step pairs, and 152 acceleration
    # candidates, all eligible. Track 1 bounces between
    # (10, 10) and (11.25, 10), so velocity alternates
    # plus and minus 2.5 m/s, velocity change 5.0 m/s
    # over a 0.5 s midpoint gap is 10.0 m/s squared, all
    # 38 candidates flagged in one run of 38 lasting
    # 19.5 s, a burst run. Track 2 runs straight east in
    # 0.5 m steps at a constant 1 m/s, acceleration 0.
    # Track 3 alternates 0.5 m and 2.5 m east steps, so
    # velocity alternates 1 and 5 m/s, velocity change
    # 4.0 over 0.5 s is exactly 8.0 m/s squared, which
    # does not count because the gate is strictly above
    # 8. Track 4 walks a 1 m square at 2 m/s, turning 90
    # degrees each step, velocity change 2.83 m/s and
    # acceleration 5.66 m/s squared, never flagged.
    # Flagged are 38 of 152, 25.0 percent. Accelerations
    # are 38 each at 10.0, 0.0, 8.0, and 5.66, so the
    # median is 6.8, the mean 5.9, and the largest 10.0.
    # Velocity changes are 38 each at 5.0, 0.0, 4.0, and
    # 2.83, so the median is 3.4, the mean 3.0, and the
    # largest 5.0. One of 4 tracks with eligible
    # candidates has a flag and a burst run, 25.0
    # percent, and the most flags on one track is 38.
    frames = []
    x3 = 10.0
    square = [(50, 50), (51, 50), (51, 51), (50, 51)]
    for i in range(40):
        if i:
            x3 += 0.5 if i % 2 == 1 else 2.5
        frames.append({"t": i * 0.5, "players": [
            {"track": 1, "team": 0,
             "pos": [10 if i % 2 == 0 else 11.25, 10]},
            {"track": 2, "team": 0,
             "pos": [10 + 0.5 * i, 20]},
            {"track": 3, "team": 1, "pos": [x3, 30]},
            {"track": 4, "team": 1,
             "pos": list(square[i % 4])}]})
    out = player_acceleration_audit(frames)
    assert out["accel_flag_mps2"] == 8.0
    assert out["max_pair_gap_s"] == 1.0
    assert out["frames_total"] == 40
    assert out["usable_frames"] == 40
    assert out["unusable_frames_excluded"] == 0
    assert out["player_entries"] == 160
    assert out["distinct_tracks"] == 4
    assert out["appearances"] == 160
    assert out["tracks_with_step_pairs"] == 4
    assert out["appearance_pairs"] == 156
    assert out["step_pairs"] == 156
    assert out["pairs_excluded_long_gap"] == 0
    assert out["pairs_excluded_nonpositive_dt"] == 0
    assert out["accel_candidates"] == 152
    assert out["eligible_candidates"] == 152
    assert out["candidates_excluded_invalid_step"] == 0
    assert out["flagged_candidates"] == 38
    assert out["flagged_share_of_eligible_pct"] == 25.0
    assert out["median_accel_mps2"] == 6.8
    assert out["mean_accel_mps2"] == 5.9
    assert out["max_accel_mps2"] == 10.0
    assert out["median_velocity_change_mps"] == 3.4
    assert out["mean_velocity_change_mps"] == 3.0
    assert out["max_velocity_change_mps"] == 5.0
    assert out["flagged_runs"] == 1
    assert out["median_run_duration_s"] == 19.5
    assert out["mean_run_duration_s"] == 19.5
    assert out["max_run_duration_s"] == 19.5
    assert out["max_run_candidates"] == 38
    assert out["burst_runs"] == 1
    assert out["burst_share_of_runs_pct"] == 100.0
    assert out["tracks_with_eligible_candidates"] == 4
    assert out["tracks_with_flag"] == 1
    assert out["tracks_with_flag_share_pct"] == 25.0
    assert out["tracks_with_burst_run"] == 1
    assert out["tracks_with_burst_share_pct"] == 25.0
    assert out["max_flags_per_track"] == 38
    assert out["small_sample"] is False
    assert "does not prove" in out["note"]
    assert "exactly 8" in out["note"]
    assert "not comparable" in out["note"]
    assert "small sample" in out["note"]


def test_player_acceleration_audit_edges():
    from app import player_acceleration_audit
    # Exclusions are counted, never guessed. Ten stored
    # frames: a non dict entry, a frame whose players
    # value is a string, and a frame with a usable
    # players list but an unusable t value are excluded
    # by cause. At t 0 track 1 is at (10, 10) with a
    # duplicate entry that adds an entry but no
    # appearance, one entry has no track id, one has an
    # unusable position, and track 3 with an unknown
    # team is at (20, 20). Both tracks then have a 1.5 s
    # long gap pair and a nonpositive time step pair,
    # both excluded, so 6 of 10 candidates touch an
    # excluded step. Track 1 steps west 1 m over exactly
    # 1.0 s, which counts, then east and west 1 m in
    # half second steps: velocity changes 3.0 m/s over a
    # 0.75 s midpoint gap (4.0 m/s squared) and 4.0 m/s
    # over 0.5 s (exactly 8.0, not flagged). Track 3
    # gives accelerations 1.07 and 3.6. So 15 entries, 14
    # appearances, 12 appearance pairs, 8 step pairs, 2
    # long gap and 2 nonpositive pairs, 10 candidates, 4
    # eligible, none flagged, median acceleration 3.8,
    # mean 4.2, largest exactly 8.0, median velocity
    # change 2.4, no run, and run stats unavailable.
    # Unusable threshold and gap values fall back to 8.0
    # and 1.0. Four eligible candidates is small sample.
    messy = player_acceleration_audit([
        "not a frame",
        {"t": 0.0, "players": "bad"},
        {"t": "soon", "players": []},
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": None, "team": 0, "pos": [12, 10]},
            {"track": 2, "team": 0, "pos": ["x", 10]},
            {"track": 3, "team": 9, "pos": [20, 20]}]},
        {"t": 0.5, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]},
            {"track": 3, "team": 9, "pos": [20, 20.1]}]},
        {"t": 2.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 3, "team": 9, "pos": [21, 20.1]}]},
        {"t": 2.0, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]},
            {"track": 3, "team": 9, "pos": [21, 20.1]}]},
        {"t": 3.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 3, "team": 9, "pos": [22, 20.1]}]},
        {"t": 3.5, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]},
            {"track": 3, "team": 9, "pos": [22.1, 20.1]}]},
        {"t": 4.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]},
            {"track": 3, "team": 9, "pos": [23.1, 20.1]}]},
    ], accel_flag_mps2=float("nan"), max_pair_gap_s=0)
    assert messy["accel_flag_mps2"] == 8.0
    assert messy["max_pair_gap_s"] == 1.0
    assert messy["frames_total"] == 10
    assert messy["usable_frames"] == 7
    assert messy["unusable_frames_excluded"] == 3
    assert messy["frames_bad_players"] == 1
    assert messy["frames_bad_time"] == 1
    assert messy["player_entries"] == 15
    assert messy["invalid_track_entries"] == 1
    assert messy["invalid_position_entries"] == 1
    assert messy["unknown_team_entries"] == 7
    assert messy["duplicate_track_entries"] == 1
    assert messy["frames_with_duplicate_track"] == 1
    assert messy["distinct_tracks"] == 2
    assert messy["appearances"] == 14
    assert messy["tracks_with_step_pairs"] == 2
    assert messy["appearance_pairs"] == 12
    assert messy["step_pairs"] == 8
    assert messy["pairs_excluded_long_gap"] == 2
    assert messy["pairs_excluded_nonpositive_dt"] == 2
    assert messy["accel_candidates"] == 10
    assert messy["eligible_candidates"] == 4
    assert messy["candidates_excluded_invalid_step"] == 6
    assert messy["flagged_candidates"] == 0
    assert messy["flagged_share_of_eligible_pct"] == 0.0
    assert messy["median_accel_mps2"] == 3.8
    assert messy["mean_accel_mps2"] == 4.2
    assert messy["max_accel_mps2"] == 8.0
    assert messy["median_velocity_change_mps"] == 2.4
    assert messy["mean_velocity_change_mps"] == 2.4
    assert messy["max_velocity_change_mps"] == 4.0
    assert messy["flagged_runs"] == 0
    assert messy["median_run_duration_s"] is None
    assert messy["max_run_candidates"] is None
    assert messy["burst_runs"] == 0
    assert messy["burst_share_of_runs_pct"] is None
    assert messy["tracks_with_eligible_candidates"] == 2
    assert messy["tracks_with_flag"] == 0
    assert messy["tracks_with_flag_share_pct"] == 0.0
    assert messy["tracks_with_burst_run"] == 0
    assert messy["max_flags_per_track"] == 0
    assert messy["small_sample"] is True


def test_player_acceleration_audit_empty():
    from app import player_acceleration_audit
    # No frames, and input that is not a list or tuple
    # at all, invent no audit number and never raise.
    for empty in (player_acceleration_audit([]),
                  player_acceleration_audit(None),
                  player_acceleration_audit(123),
                  player_acceleration_audit("not frames")):
        assert empty["frames_total"] == 0
        assert empty["usable_frames"] == 0
        assert empty["unusable_frames_excluded"] == 0
        assert empty["player_entries"] == 0
        assert empty["distinct_tracks"] == 0
        assert empty["appearances"] == 0
        assert empty["step_pairs"] == 0
        assert empty["accel_candidates"] == 0
        assert empty["eligible_candidates"] == 0
        assert empty["flagged_candidates"] == 0
        assert empty["flagged_share_of_eligible_pct"] is None
        assert empty["median_accel_mps2"] is None
        assert empty["mean_accel_mps2"] is None
        assert empty["max_accel_mps2"] is None
        assert empty["median_velocity_change_mps"] is None
        assert empty["flagged_runs"] == 0
        assert empty["median_run_duration_s"] is None
        assert empty["max_run_candidates"] is None
        assert empty["burst_runs"] == 0
        assert empty["burst_share_of_runs_pct"] is None
        assert empty["tracks_with_flag_share_pct"] is None
        assert empty["max_flags_per_track"] is None
        assert empty["small_sample"] is True
    # Frames that are all unusable are counted as
    # excluded by cause and form no candidate.
    no_usable = player_acceleration_audit(
        [{"t": 0.0},
         {"players": []},
         42])
    assert no_usable["frames_total"] == 3
    assert no_usable["usable_frames"] == 0
    assert no_usable["unusable_frames_excluded"] == 3
    assert no_usable["frames_bad_players"] == 1
    assert no_usable["frames_bad_time"] == 1
    assert no_usable["accel_candidates"] == 0
    # One track at a constant 2 m/s: the flagged share
    # and acceleration are real zeros, but the run stats
    # and burst share stay unavailable because no flag
    # was observed.
    steady = player_acceleration_audit([
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [10, 10]}]},
        {"t": 0.5, "players": [
            {"track": 1, "team": 0, "pos": [11, 10]}]},
        {"t": 1.0, "players": [
            {"track": 1, "team": 0, "pos": [12, 10]}]}])
    assert steady["usable_frames"] == 3
    assert steady["appearances"] == 3
    assert steady["step_pairs"] == 2
    assert steady["accel_candidates"] == 1
    assert steady["eligible_candidates"] == 1
    assert steady["flagged_candidates"] == 0
    assert steady["flagged_share_of_eligible_pct"] == 0.0
    assert steady["median_accel_mps2"] == 0.0
    assert steady["max_accel_mps2"] == 0.0
    assert steady["flagged_runs"] == 0
    assert steady["median_run_duration_s"] is None
    assert steady["max_run_candidates"] is None
    assert steady["burst_runs"] == 0
    assert steady["burst_share_of_runs_pct"] is None
    assert steady["tracks_with_flag"] == 0
    assert steady["tracks_with_flag_share_pct"] == 0.0
    assert steady["max_flags_per_track"] == 0
    assert steady["small_sample"] is True


def test_player_acceleration_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end. The
    # demo stores 151 frames with all 22 simulated
    # players in every frame, so 3322 appearances, 3300
    # step pairs, and 149 candidates per track, 3278 in
    # all, all eligible. Simulated positions are a home
    # spot plus a ball pull plus fresh gaussian noise
    # redrawn every sample, and acceleration divides
    # that noise by the 0.2 s midpoint gap, so implied
    # accelerations are noise dominated: 3054 of 3278
    # candidates, 93.2 percent, flag strictly above 8
    # m/s squared, with median 25.6 and largest 87.8.
    # That high share is the expected fingerprint of
    # redrawn noise at a fast sample rate, a scale check
    # on the maths, not a claim about real footage,
    # where a real explosive first step can also flag.
    demo = demo_result()
    assert demo["version"] == 57
    assert "player_acceleration_audit" in demo
    audit = demo["player_acceleration_audit"]
    assert audit["frames_total"] == 151
    assert audit["usable_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["frames_bad_players"] == 0
    assert audit["frames_bad_time"] == 0
    assert audit["player_entries"] == 3322
    assert audit["distinct_tracks"] == 22
    assert audit["appearances"] == 3322
    assert audit["tracks_with_step_pairs"] == 22
    assert audit["appearance_pairs"] == 3300
    assert audit["step_pairs"] == 3300
    assert audit["pairs_excluded_long_gap"] == 0
    assert audit["pairs_excluded_nonpositive_dt"] == 0
    assert audit["accel_candidates"] == 3278
    assert audit["eligible_candidates"] == 3278
    assert audit["candidates_excluded_invalid_step"] == 0
    assert audit["flagged_candidates"] == 3054
    assert audit["flagged_share_of_eligible_pct"] == 93.2
    assert audit["median_accel_mps2"] == 25.6
    assert audit["mean_accel_mps2"] == 27.1
    assert audit["max_accel_mps2"] == 87.8
    assert audit["median_velocity_change_mps"] == 5.1
    assert audit["mean_velocity_change_mps"] == 5.4
    assert audit["max_velocity_change_mps"] == 17.6
    assert audit["flagged_runs"] == 221
    assert audit["median_run_duration_s"] == 2.0
    assert audit["mean_run_duration_s"] == 2.96
    assert audit["max_run_duration_s"] == 16.2
    assert audit["max_run_candidates"] == 80
    assert audit["burst_runs"] == 184
    assert audit["burst_share_of_runs_pct"] == 83.3
    assert audit["tracks_with_eligible_candidates"] == 22
    assert audit["tracks_with_flag"] == 22
    assert audit["tracks_with_flag_share_pct"] == 100.0
    assert audit["tracks_with_burst_run"] == 22
    assert audit["tracks_with_burst_share_pct"] == 100.0
    assert audit["max_flags_per_track"] == 144
    assert audit["small_sample"] is False


def test_team_count_balance_audit():
    from app import team_count_balance_audit
    # Synthetic hand check. 40 usable frames half a
    # second apart in four blocks: 20 frames at 11
    # beside 11, then 10 frames at 12 beside 10, then
    # 5 frames at 8 beside 12, then 5 frames at 7
    # beside 7 plus 1 unknown team appearance. Team 0
    # appearances are 220 plus 120 plus 40 plus 35,
    # 415, team 1 the same 415 by symmetry, unknown 5,
    # total 835, so each team share is 49.7 percent and
    # unknown 0.6 percent. Distinct tracks are 12 plus
    # 12 plus 1 unknown, 25. Team counts have median
    # 11, mean 415 over 40 is 10.375, rounded 10.4,
    # smallest 7, largest 12 for both teams. Absolute
    # differences are 0 in 25 frames, 2 in 10, and 4 in
    # 5, so median 0, mean 1.0, largest 4, and the mean
    # signed difference is 0. Exactly 11 is full and
    # not overfull, so 20 frames are both at max, 50.0
    # percent. Overfull frames are the 10 plus 5 block,
    # 15 frames, 37.5 percent, 10 for team 0 and 5 for
    # team 1, never both, excess 1 per overfull frame,
    # 15 excess appearances, largest frame excess 1.
    # The overfull block is one run of 15 consecutive
    # usable frames from t 10.0 to t 17.0, duration
    # 7.0 s, a sustained run. Imbalanced frames at a
    # difference of at least 4 are the 5 frames at 8
    # beside 12, exactly 4 counts, 12.5 percent, all
    # with team 1 ahead.
    frames = []
    for i in range(40):
        if i < 20:
            count0, count1, unknown = 11, 11, 0
        elif i < 30:
            count0, count1, unknown = 12, 10, 0
        elif i < 35:
            count0, count1, unknown = 8, 12, 0
        else:
            count0, count1, unknown = 7, 7, 1
        players = (
            [{"track": n + 1, "team": 0,
              "pos": [10 + n, 10]} for n in range(count0)]
            + [{"track": 101 + n, "team": 1,
                "pos": [10 + n, 50]} for n in range(count1)]
            + [{"track": 201, "team": 7,
                "pos": [52, 34]}] * unknown)
        frames.append({"t": i * 0.5, "players": players})
    out = team_count_balance_audit(frames)
    assert out["max_team_players"] == 11
    assert out["imbalance_gap_players"] == 4
    assert out["frames_total"] == 40
    assert out["usable_frames"] == 40
    assert out["unusable_frames_excluded"] == 0
    assert out["player_entries"] == 835
    assert out["unknown_team_entries"] == 5
    assert out["distinct_tracks"] == 25
    assert out["distinct_tracks_team0"] == 12
    assert out["distinct_tracks_team1"] == 12
    assert out["tracks_with_both_team_labels"] == 0
    assert out["tracks_with_unknown_label"] == 1
    assert out["appearances"] == 835
    assert out["appearances_team0"] == 415
    assert out["appearances_team1"] == 415
    assert out["appearances_unknown_team"] == 5
    assert out["appearances_team0_share_pct"] == 49.7
    assert out["appearances_team1_share_pct"] == 49.7
    assert out["appearances_unknown_team_share_pct"] == 0.6
    assert out["median_count_team0"] == 11.0
    assert out["mean_count_team0"] == 10.4
    assert out["min_count_team0"] == 7
    assert out["max_count_team0"] == 12
    assert out["median_count_team1"] == 11.0
    assert out["mean_count_team1"] == 10.4
    assert out["min_count_team1"] == 7
    assert out["max_count_team1"] == 12
    assert out["median_abs_count_difference"] == 0.0
    assert out["mean_abs_count_difference"] == 1.0
    assert out["max_abs_count_difference"] == 4
    assert out["mean_signed_count_difference"] == 0.0
    assert out["frames_at_max_team0"] == 20
    assert out["frames_at_max_team1"] == 20
    assert out["frames_both_at_max"] == 20
    assert out["frames_both_at_max_share_pct"] == 50.0
    assert out["frames_overfull"] == 15
    assert out["frames_overfull_share_pct"] == 37.5
    assert out["frames_overfull_team0"] == 10
    assert out["frames_overfull_team1"] == 5
    assert out["frames_both_overfull"] == 0
    assert out["excess_appearances"] == 15
    assert out["max_frame_excess"] == 1
    assert out["frames_imbalanced"] == 5
    assert out["frames_imbalanced_share_pct"] == 12.5
    assert out["frames_team0_ahead_by_gap"] == 0
    assert out["frames_team1_ahead_by_gap"] == 5
    assert out["frames_team0_zero"] == 0
    assert out["frames_team1_zero"] == 0
    assert out["frames_no_appearances"] == 0
    assert out["overfull_runs"] == 1
    assert out["median_run_frames"] == 15.0
    assert out["mean_run_frames"] == 15.0
    assert out["max_run_frames"] == 15
    assert out["median_run_duration_s"] == 7.0
    assert out["mean_run_duration_s"] == 7.0
    assert out["max_run_duration_s"] == 7.0
    assert out["sustained_runs"] == 1
    assert out["sustained_share_of_runs_pct"] == 100.0
    assert out["small_sample"] is False
    assert "does not prove" in out["note"]
    assert "exactly 11" in out["note"]
    assert "referee" in out["note"]
    assert "small sample" in out["note"]


def test_team_count_balance_audit_edges():
    from app import team_count_balance_audit
    # Exclusions are counted, never guessed, and an
    # unusable frame breaks an overfull run. Stored
    # frames: an overfull frame at t 0 with 12 team 0
    # tracks plus a duplicate entry, an entry with no
    # track id, an entry with an unusable position, a
    # bool team entry and a string team entry that are
    # unknown team appearances, then a non dict frame,
    # then another overfull frame at t 1.0 with 13
    # beside 12, then a frame whose players value is a
    # string, a frame with an unusable t value, and an
    # empty usable frame at t 2.0. Usable frames are 3,
    # unusable 3, one bad players and one bad time.
    # Appearances are 14 plus 25 plus 0, 39, split 25
    # team 0, 12 team 1, and 2 unknown. Excess is 1 in
    # the first frame and 2 plus 1 in the second, 4 in
    # all, largest frame excess 3, and the one both
    # overfull frame is the second. The two overfull
    # frames form two runs of 1 frame each because the
    # non dict frame breaks continuity, durations 0,
    # no sustained run. The empty frame is the one
    # frame with both team counts zero and no
    # appearances. Track 1 carries team 0 in the first
    # frame and team 1 in the second, the one track
    # with both labels.
    def side(start, count, team):
        return [{"track": start + n, "team": team,
                 "pos": [10 + n, 10]} for n in range(count)]
    first = (side(1, 12, 0)
             + [{"track": 1, "team": 0, "pos": [10, 10]},
                {"team": 0, "pos": [10, 10]},
                {"track": 90, "team": 0, "pos": ["x", 10]},
                {"track": 91, "team": True,
                 "pos": [30, 30]},
                {"track": 92, "team": "0",
                 "pos": [31, 30]}])
    second = side(1, 13, 0) + side(101, 12, 1)
    # Move track 1 to team 1 in the second frame by
    # relabelling its entry and adding track 14 to
    # team 0, keeping counts at 13 beside 12 plus the
    # relabelled track making team 1 count 13. Undo
    # that by dropping one team 1 track instead.
    second[0] = {"track": 1, "team": 1, "pos": [10, 10]}
    second = second[:-1]
    second.append({"track": 14, "team": 0,
                   "pos": [24, 10]})
    out = team_count_balance_audit([
        {"t": 0.0, "players": first},
        "not a frame",
        {"t": 1.0, "players": second},
        {"t": 1.5, "players": "not players"},
        {"t": "soon", "players": []},
        {"t": 2.0, "players": []}])
    assert out["frames_total"] == 6
    assert out["usable_frames"] == 3
    assert out["unusable_frames_excluded"] == 3
    assert out["frames_bad_players"] == 1
    assert out["frames_bad_time"] == 1
    assert out["player_entries"] == 40
    assert out["invalid_track_entries"] == 1
    assert out["invalid_position_entries"] == 1
    assert out["unknown_team_entries"] == 2
    assert out["duplicate_track_entries"] == 1
    assert out["frames_with_duplicate_track"] == 1
    assert out["appearances"] == 39
    assert out["appearances_team0"] == 25
    assert out["appearances_team1"] == 12
    assert out["appearances_unknown_team"] == 2
    assert out["tracks_with_both_team_labels"] == 1
    assert out["tracks_with_unknown_label"] == 2
    assert out["max_count_team0"] == 13
    assert out["max_count_team1"] == 12
    assert out["min_count_team0"] == 0
    assert out["frames_overfull"] == 2
    assert out["frames_overfull_team0"] == 2
    assert out["frames_overfull_team1"] == 1
    assert out["frames_both_overfull"] == 1
    assert out["excess_appearances"] == 4
    assert out["max_frame_excess"] == 3
    assert out["frames_team0_zero"] == 1
    assert out["frames_team1_zero"] == 2
    assert out["frames_no_appearances"] == 1
    assert out["overfull_runs"] == 2
    assert out["max_run_frames"] == 1
    assert out["max_run_duration_s"] == 0.0
    assert out["sustained_runs"] == 0
    assert out["sustained_share_of_runs_pct"] == 0.0
    assert out["small_sample"] is True
    # A smaller sided cap is honoured and unusable
    # settings fall back to the defaults.
    capped = team_count_balance_audit(
        [{"t": 0.0, "players": side(1, 8, 0)
          + side(101, 7, 1)}],
        max_team_players=7, imbalance_gap_players=1)
    assert capped["max_team_players"] == 7
    assert capped["frames_overfull"] == 1
    assert capped["excess_appearances"] == 1
    assert capped["frames_imbalanced"] == 1
    fallback = team_count_balance_audit(
        [], max_team_players=0, imbalance_gap_players="x")
    assert fallback["max_team_players"] == 11
    assert fallback["imbalance_gap_players"] == 4


def test_team_count_balance_audit_empty():
    from app import team_count_balance_audit
    # No frames and non list input invent no audit
    # number: count stats and shares are unavailable,
    # not zero.
    for empty in (team_count_balance_audit([]),
                  team_count_balance_audit(None),
                  team_count_balance_audit(123),
                  team_count_balance_audit("not frames")):
        assert empty["frames_total"] == 0
        assert empty["usable_frames"] == 0
        assert empty["appearances"] == 0
        assert empty["appearances_team0_share_pct"] is None
        assert empty["median_count_team0"] is None
        assert empty["mean_count_team1"] is None
        assert empty["max_count_team0"] is None
        assert empty["max_abs_count_difference"] is None
        assert empty["frames_overfull_share_pct"] is None
        assert empty["max_frame_excess"] is None
        assert empty["overfull_runs"] == 0
        assert empty["median_run_frames"] is None
        assert empty["max_run_duration_s"] is None
        assert empty["sustained_share_of_runs_pct"] is None
        assert empty["small_sample"] is True
    # All unusable frames are counted by cause and
    # still invent no count.
    no_usable = team_count_balance_audit(
        ["junk", {"t": 0.0, "players": "junk"},
         {"t": None, "players": []}])
    assert no_usable["frames_total"] == 3
    assert no_usable["usable_frames"] == 0
    assert no_usable["unusable_frames_excluded"] == 3
    assert no_usable["frames_bad_players"] == 1
    assert no_usable["frames_bad_time"] == 1
    assert no_usable["median_count_team0"] is None
    # One balanced usable frame has real zero overfull
    # and imbalanced shares but unavailable run stats.
    balanced = team_count_balance_audit([{"t": 0.0,
        "players": [{"track": 1, "team": 0,
                     "pos": [10, 10]},
                    {"track": 2, "team": 1,
                     "pos": [90, 50]}]}])
    assert balanced["usable_frames"] == 1
    assert balanced["median_count_team0"] == 1.0
    assert balanced["frames_overfull"] == 0
    assert balanced["frames_overfull_share_pct"] == 0.0
    assert balanced["frames_imbalanced_share_pct"] == 0.0
    assert balanced["excess_appearances"] == 0
    assert balanced["max_frame_excess"] == 0
    assert balanced["overfull_runs"] == 0
    assert balanced["median_run_frames"] is None
    assert balanced["sustained_share_of_runs_pct"] is None


def test_team_count_balance_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end. The
    # demo stores 151 frames with 11 simulated players
    # per team in every frame, so 1661 appearances per
    # team, 3322 in all, median and mean counts 11,
    # difference 0, every frame both teams full, and no
    # overfull or imbalanced frame. That is the
    # expected fingerprint of a simulation that fields
    # exactly 11 a side with no referee track, a scale
    # check on the maths, not a claim about real
    # footage, where a tracked referee alone would make
    # one team show 12.
    demo = demo_result()
    assert demo["version"] == 57
    assert "team_count_balance_audit" in demo
    audit = demo["team_count_balance_audit"]
    assert audit["frames_total"] == 151
    assert audit["usable_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["player_entries"] == 3322
    assert audit["distinct_tracks"] == 22
    assert audit["distinct_tracks_team0"] == 11
    assert audit["distinct_tracks_team1"] == 11
    assert audit["tracks_with_both_team_labels"] == 0
    assert audit["appearances"] == 3322
    assert audit["appearances_team0"] == 1661
    assert audit["appearances_team1"] == 1661
    assert audit["appearances_unknown_team"] == 0
    assert audit["appearances_team0_share_pct"] == 50.0
    assert audit["median_count_team0"] == 11.0
    assert audit["mean_count_team0"] == 11.0
    assert audit["min_count_team0"] == 11
    assert audit["max_count_team0"] == 11
    assert audit["median_count_team1"] == 11.0
    assert audit["max_count_team1"] == 11
    assert audit["median_abs_count_difference"] == 0.0
    assert audit["max_abs_count_difference"] == 0
    assert audit["frames_both_at_max"] == 151
    assert audit["frames_both_at_max_share_pct"] == 100.0
    assert audit["frames_overfull"] == 0
    assert audit["frames_overfull_share_pct"] == 0.0
    assert audit["excess_appearances"] == 0
    assert audit["frames_imbalanced"] == 0
    assert audit["overfull_runs"] == 0
    assert audit["median_run_frames"] is None
    assert audit["sustained_runs"] == 0
    assert audit["small_sample"] is False


def test_boundary_clamp_audit():
    from app import boundary_clamp_audit
    # Synthetic hand check. 40 usable frames half a
    # second apart, 5 tracks in every frame, 200
    # appearances. Track 1 (team 0) sits on the low x
    # line at x 0 in all 40 frames. Track 2 (team 1)
    # sits in the high x, high y corner at 105, 68 for
    # the first 10 frames, then interior. Track 3
    # (team 1) sits in the near band at x 0.5 in all 40
    # frames. Track 4 (team 0) is interior in all 40.
    # Track 5 (unknown team label 7) sits on the high
    # y line for 5 frames, outside at x minus 2 for 5
    # frames, then interior for 30. On boundary
    # appearances are 40 plus 10 plus 5, 55, 27.5
    # percent. Near band 40, 20.0 percent, interior
    # 30 plus 40 plus 30, 100, 50.0 percent, outside
    # 5, 2.5 percent, and 55 plus 40 plus 100 plus 5
    # is the 200 total. The on boundary to near band
    # ratio is 55 over 40, 1.375, stored rounded 1.38.
    # Sides are low x 40, high x 10, low y 0, high y
    # 10 plus 5, 15, summing to 65 because the 10
    # corner appearances count on both sides. On
    # boundary by team is 40 team 0, 10 team 1, 5
    # unknown. Every frame carries an on boundary
    # appearance because track 1 never leaves the
    # line, counts per frame are 3 in 5 frames, 2 in
    # 5, and 1 in 30, so median 1, mean 55 over 40 is
    # 1.375 stored 1.4, largest 3. Distinct tracks 5,
    # ever on boundary 3, 60.0 percent, most on one
    # track 40. Pinned runs are track 1 low x for 40
    # frames over 19.5 s, track 2 high x and high y
    # for 10 frames each over 4.5 s, and track 5 high
    # y for 5 frames over 2.0 s: 4 runs, median 10
    # frames, mean 65 over 4 is 16.25 stored 16.2,
    # longest 40, median duration 4.5 s, mean 30.5
    # over 4 is 7.625 stored 7.62, longest 19.5 s, all
    # 4 sustained at 3 or more frames, 3 tracks with
    # a sustained run.
    frames = []
    for i in range(40):
        players = [
            {"track": 1, "team": 0,
             "pos": [0, 10 + i * 0.5]},
            {"track": 2, "team": 1,
             "pos": [105, 68] if i < 10 else [50, 34]},
            {"track": 3, "team": 1, "pos": [0.5, 20]},
            {"track": 4, "team": 0, "pos": [52, 34]},
            {"track": 5, "team": 7,
             "pos": ([30, 68] if i < 5 else
                     [-2, 34] if i < 10 else [60, 40])}]
        frames.append({"t": i * 0.5, "players": players})
    out = boundary_clamp_audit(frames)
    assert out["edge_tolerance_m"] == 0.01
    assert out["near_band_m"] == 1.0
    assert out["frames_total"] == 40
    assert out["usable_frames"] == 40
    assert out["unusable_frames_excluded"] == 0
    assert out["player_entries"] == 200
    assert out["unknown_team_entries"] == 40
    assert out["distinct_tracks"] == 5
    assert out["appearances"] == 200
    assert out["on_boundary_appearances"] == 55
    assert out["on_boundary_share_pct"] == 27.5
    assert out["near_band_appearances"] == 40
    assert out["near_band_share_pct"] == 20.0
    assert out["interior_appearances"] == 100
    assert out["interior_share_pct"] == 50.0
    assert out["outside_appearances"] == 5
    assert out["outside_share_pct"] == 2.5
    assert out["on_boundary_to_near_band_ratio"] == 1.38
    assert out["on_boundary_low_x"] == 40
    assert out["on_boundary_high_x"] == 10
    assert out["on_boundary_low_y"] == 0
    assert out["on_boundary_high_y"] == 15
    assert out["corner_appearances"] == 10
    assert out["on_boundary_team0"] == 40
    assert out["on_boundary_team1"] == 10
    assert out["on_boundary_unknown_team"] == 5
    assert out["frames_with_on_boundary"] == 40
    assert out["frames_with_on_boundary_share_pct"] == 100.0
    assert out["median_on_boundary_per_frame"] == 1.0
    assert out["mean_on_boundary_per_frame"] == 1.4
    assert out["max_on_boundary_per_frame"] == 3
    assert out["tracks_ever_on_boundary"] == 3
    assert out["tracks_ever_on_boundary_share_pct"] == 60.0
    assert out["max_on_boundary_per_track"] == 40
    assert out["pinned_runs"] == 4
    assert out["median_run_frames"] == 10.0
    assert out["mean_run_frames"] == 16.2
    assert out["max_run_frames"] == 40
    assert out["median_run_duration_s"] == 4.5
    assert out["mean_run_duration_s"] == 7.62
    assert out["max_run_duration_s"] == 19.5
    assert out["sustained_runs"] == 4
    assert out["sustained_share_of_runs_pct"] == 100.0
    assert out["tracks_with_sustained_run"] == 3
    assert out["small_sample"] is False
    assert "does not prove" in out["note"]
    assert "exactly 0.01" in out["note"]
    assert "clamps" in out["note"]
    assert "small sample" in out["note"]


def test_boundary_clamp_audit_edges():
    from app import boundary_clamp_audit
    # Exclusions are counted, never guessed, and an
    # unusable frame breaks a pinned run. First usable
    # frame at t 0: track 1 at x 0.01, exactly the
    # tolerance, on boundary, plus a duplicate entry
    # for track 1, an entry with no track id, an entry
    # with an unusable position, track 91 with a bool
    # team in the low x, low y corner, track 92 with a
    # string team at x 1, exactly the near band edge,
    # track 93 at 104.99, 67.99, exactly tolerance
    # from the high x and high y lines, and track 94
    # at x minus 0.01, outside and never on boundary.
    # Then a non dict frame, then a usable frame at
    # t 1.0 with track 1 back on the low x line and
    # track 2 at x 0.02 in the near band, then a bad
    # players frame, a bad t frame, and an empty
    # usable frame. Usable frames 3, unusable 3.
    # Appearances are 5 plus 2 plus 0, 7: on boundary
    # 4, near band 2, interior 0, outside 1, ratio 2.0.
    # Sides low x 3, low y 1, high x 1, high y 1, with
    # 2 corner appearances. On boundary by team is 2
    # team 0, 1 team 1, 1 unknown. Frames with an on
    # boundary appearance are 2 of 3, 66.7 percent,
    # per frame counts 3, 1, 0, median 1, mean 1.3,
    # largest 3. Distinct tracks 6, ever on boundary
    # 3, 50.0 percent, most on one track 2. Pinned
    # runs are the 5 track side pairs in the first
    # frame plus track 1 low x again after the break,
    # 6 runs of 1 frame, no sustained run.
    out = boundary_clamp_audit([
        {"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [0.01, 34]},
            {"track": 1, "team": 0, "pos": [0.01, 34]},
            {"team": 0, "pos": [10, 10]},
            {"track": 90, "team": 0, "pos": ["x", 10]},
            {"track": 91, "team": True, "pos": [0, 0]},
            {"track": 92, "team": "0", "pos": [1, 34]},
            {"track": 93, "team": 1,
             "pos": [104.99, 67.99]},
            {"track": 94, "team": 1,
             "pos": [-0.01, 34]}]},
        "not a frame",
        {"t": 1.0, "players": [
            {"track": 1, "team": 0, "pos": [0, 34]},
            {"track": 2, "team": 1, "pos": [0.02, 34]}]},
        {"t": 1.5, "players": "not players"},
        {"t": "soon", "players": []},
        {"t": 2.0, "players": []}])
    assert out["frames_total"] == 6
    assert out["usable_frames"] == 3
    assert out["unusable_frames_excluded"] == 3
    assert out["frames_bad_players"] == 1
    assert out["frames_bad_time"] == 1
    assert out["player_entries"] == 8
    assert out["invalid_track_entries"] == 1
    assert out["invalid_position_entries"] == 1
    assert out["unknown_team_entries"] == 2
    assert out["duplicate_track_entries"] == 1
    assert out["frames_with_duplicate_track"] == 1
    assert out["distinct_tracks"] == 6
    assert out["appearances"] == 7
    assert out["on_boundary_appearances"] == 4
    assert out["near_band_appearances"] == 2
    assert out["interior_appearances"] == 0
    assert out["outside_appearances"] == 1
    assert out["on_boundary_to_near_band_ratio"] == 2.0
    assert out["on_boundary_low_x"] == 3
    assert out["on_boundary_low_y"] == 1
    assert out["on_boundary_high_x"] == 1
    assert out["on_boundary_high_y"] == 1
    assert out["corner_appearances"] == 2
    assert out["on_boundary_team0"] == 2
    assert out["on_boundary_team1"] == 1
    assert out["on_boundary_unknown_team"] == 1
    assert out["frames_with_on_boundary"] == 2
    assert out["frames_with_on_boundary_share_pct"] == 66.7
    assert out["median_on_boundary_per_frame"] == 1.0
    assert out["mean_on_boundary_per_frame"] == 1.3
    assert out["max_on_boundary_per_frame"] == 3
    assert out["tracks_ever_on_boundary"] == 3
    assert out["tracks_ever_on_boundary_share_pct"] == 50.0
    assert out["max_on_boundary_per_track"] == 2
    assert out["pinned_runs"] == 6
    assert out["max_run_frames"] == 1
    assert out["max_run_duration_s"] == 0.0
    assert out["sustained_runs"] == 0
    assert out["sustained_share_of_runs_pct"] == 0.0
    assert out["tracks_with_sustained_run"] == 0
    assert out["small_sample"] is True
    # Custom tolerance and band are honoured at their
    # exact edges, and unusable settings fall back.
    custom = boundary_clamp_audit(
        [{"t": 0.0, "players": [
            {"track": 1, "team": 0, "pos": [0.5, 34]},
            {"track": 2, "team": 0, "pos": [2, 34]},
            {"track": 3, "team": 1, "pos": [2.5, 34]}]}],
        edge_tolerance_m=0.5, near_band_m=2.0)
    assert custom["edge_tolerance_m"] == 0.5
    assert custom["near_band_m"] == 2.0
    assert custom["on_boundary_appearances"] == 1
    assert custom["near_band_appearances"] == 1
    assert custom["interior_appearances"] == 1
    fallback = boundary_clamp_audit(
        [], edge_tolerance_m=-1, near_band_m="x")
    assert fallback["edge_tolerance_m"] == 0.01
    assert fallback["near_band_m"] == 1.0
    narrow = boundary_clamp_audit(
        [], edge_tolerance_m=0.5, near_band_m=0.5)
    assert narrow["near_band_m"] == 1.0


def test_boundary_clamp_audit_empty():
    from app import boundary_clamp_audit
    # No frames and non list input invent no audit
    # number: shares, ratio, and run stats are
    # unavailable, not zero.
    for empty in (boundary_clamp_audit([]),
                  boundary_clamp_audit(None),
                  boundary_clamp_audit(123),
                  boundary_clamp_audit("not frames")):
        assert empty["frames_total"] == 0
        assert empty["usable_frames"] == 0
        assert empty["appearances"] == 0
        assert empty["on_boundary_share_pct"] is None
        assert empty["on_boundary_to_near_band_ratio"] is None
        assert empty["median_on_boundary_per_frame"] is None
        assert empty["max_on_boundary_per_frame"] is None
        assert empty["tracks_ever_on_boundary_share_pct"] is None
        assert empty["max_on_boundary_per_track"] is None
        assert empty["pinned_runs"] == 0
        assert empty["median_run_frames"] is None
        assert empty["max_run_duration_s"] is None
        assert empty["sustained_share_of_runs_pct"] is None
        assert empty["small_sample"] is True
    # All unusable frames are counted by cause and
    # still invent no share.
    no_usable = boundary_clamp_audit(
        ["junk", {"t": 0.0, "players": "junk"},
         {"t": None, "players": []}])
    assert no_usable["frames_total"] == 3
    assert no_usable["usable_frames"] == 0
    assert no_usable["unusable_frames_excluded"] == 3
    assert no_usable["frames_bad_players"] == 1
    assert no_usable["frames_bad_time"] == 1
    assert no_usable["on_boundary_share_pct"] is None
    # One interior usable frame has a real zero on
    # boundary share but an unavailable ratio, because
    # the near band is empty, and unavailable run
    # stats, because no pinned run was observed.
    interior = boundary_clamp_audit([{"t": 0.0,
        "players": [{"track": 1, "team": 0,
                     "pos": [52, 34]}]}])
    assert interior["usable_frames"] == 1
    assert interior["on_boundary_appearances"] == 0
    assert interior["on_boundary_share_pct"] == 0.0
    assert interior["interior_share_pct"] == 100.0
    assert interior["on_boundary_to_near_band_ratio"] is None
    assert interior["max_on_boundary_per_track"] is None
    assert interior["pinned_runs"] == 0
    assert interior["median_run_frames"] is None
    assert interior["sustained_share_of_runs_pct"] is None


def test_boundary_clamp_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end. The
    # demo clips every simulated position into the
    # rectangle from 2, 2 to 103, 66, at least 2 m
    # from every line, so all 3322 appearances in 151
    # frames are interior, none on boundary, none in
    # the near band, none outside, the ratio is
    # unavailable because the band is empty, and there
    # is no pinned run. That is the expected
    # fingerprint of a simulation that never lets a
    # player reach a line, a scale check on the maths,
    # not a claim about real footage, where wide
    # players honestly store on the touchline.
    demo = demo_result()
    assert demo["version"] == 57
    assert "boundary_clamp_audit" in demo
    audit = demo["boundary_clamp_audit"]
    assert audit["frames_total"] == 151
    assert audit["usable_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["player_entries"] == 3322
    assert audit["distinct_tracks"] == 22
    assert audit["appearances"] == 3322
    assert audit["on_boundary_appearances"] == 0
    assert audit["on_boundary_share_pct"] == 0.0
    assert audit["near_band_appearances"] == 0
    assert audit["interior_appearances"] == 3322
    assert audit["interior_share_pct"] == 100.0
    assert audit["outside_appearances"] == 0
    assert audit["on_boundary_to_near_band_ratio"] is None
    assert audit["corner_appearances"] == 0
    assert audit["frames_with_on_boundary"] == 0
    assert audit["median_on_boundary_per_frame"] == 0.0
    assert audit["max_on_boundary_per_frame"] == 0
    assert audit["tracks_ever_on_boundary"] == 0
    assert audit["max_on_boundary_per_track"] is None
    assert audit["pinned_runs"] == 0
    assert audit["median_run_frames"] is None
    assert audit["sustained_runs"] == 0
    assert audit["small_sample"] is False


def test_ball_ownership_margin_audit():
    from app import ball_ownership_margin_audit
    # Synthetic hand check. 40 usable frames half a
    # second apart, 4 tracks in every frame, ball fixed
    # at 50, 34, 160 appearances. Frames 0 to 9: track
    # 1 (team 0) on the ball, distance 0, track 2 (team
    # 1) 0.4 m away, margin 0.4, contested by an
    # opponent. Frames 10 to 19: track 2 owns at 1.0 m,
    # track 3 (team 0) runner up at 2.5 m, margin 1.5,
    # not contested. Frames 20 to 24: track 3 owns at
    # 2.0 m, near the 2.2 m cutoff, track 4 (team 1)
    # runner up at 2.5 m, margin exactly 0.5, contested
    # by an opponent. Frames 25 to 29: nobody inside
    # 2.2 m, nearest 5 m, no owner. Frames 30 to 34:
    # track 4 owns at 1.0 m, track 2 runner up at 1.3 m,
    # margin 0.3, contested by a teammate. Frames 35 to
    # 39: track 1 owns at 0.5 m, runner up 10 m away,
    # margin 9.5. Owned frames 35 of 40, 87.5 percent,
    # 20 team 0 and 15 team 1, 5 with a ball but no
    # owner. Owner distances are 0 ten times, 0.5 five
    # times, 1.0 fifteen times, 2.0 five times, so
    # median 1.0, mean 27.5 over 35 stored rounded
    # 0.79, largest 2.0. Margins are 0.3 five times,
    # 0.4 ten times, 0.5 five times, 1.5 ten times, 9.5
    # five times, so median 0.5, mean 70.5 over 35
    # stored rounded 2.01, smallest 0.3. Contested
    # frames 20, 57.1 percent of owned, 15 by an
    # opponent, 42.9 percent of owned, 5 by a teammate.
    # Near cutoff frames 5, 14.3 percent of owned.
    # Spells are 10, 10, 5, 5, and 5 frames, median 5,
    # mean 7.0, longest 10, durations 4.5, 4.5, 2.0,
    # 2.0, and 2.0 s, median 2.0, mean 3.0, longest
    # 4.5, all 5 stable. Distinct owners 4, most owned
    # frames on one track 15 (track 1), owner changes
    # between consecutive owned frames 3, because the
    # no owner stretch breaks the chain.
    frames = []
    for i in range(40):
        if i < 10:
            pos = {1: (0, 50, 34), 2: (1, 50.4, 34),
                   3: (0, 20, 34), 4: (1, 80, 34)}
        elif i < 20:
            pos = {1: (0, 20, 30), 2: (1, 51, 34),
                   3: (0, 52.5, 34), 4: (1, 80, 34)}
        elif i < 25:
            pos = {1: (0, 20, 30), 2: (1, 80, 30),
                   3: (0, 48, 34), 4: (1, 47.5, 34)}
        elif i < 30:
            pos = {1: (0, 45, 34), 2: (1, 80, 30),
                   3: (0, 20, 30), 4: (1, 80, 40)}
        elif i < 35:
            pos = {1: (0, 20, 30), 2: (1, 50, 35.3),
                   3: (0, 20, 40), 4: (1, 50, 35)}
        else:
            pos = {1: (0, 50.5, 34), 2: (1, 60, 34),
                   3: (0, 20, 30), 4: (1, 80, 34)}
        frames.append({
            "t": i * 0.5, "ball": [50, 34],
            "players": [{"track": k, "team": v[0],
                         "pos": [v[1], v[2]]}
                        for k, v in pos.items()]})
    out = ball_ownership_margin_audit(frames)
    assert out["owner_radius_m"] == 2.2
    assert out["contested_margin_m"] == 0.5
    assert out["frames_total"] == 40
    assert out["usable_frames"] == 40
    assert out["unusable_frames_excluded"] == 0
    assert out["frames_no_ball"] == 0
    assert out["frames_bad_ball"] == 0
    assert out["frames_ball_no_owner"] == 5
    assert out["player_entries"] == 160
    assert out["appearances"] == 160
    assert out["owned_frames"] == 35
    assert out["owned_share_pct"] == 87.5
    assert out["owned_team0"] == 20
    assert out["owned_team1"] == 15
    assert out["owned_unknown_team"] == 0
    assert out["median_owner_distance_m"] == 1.0
    assert out["mean_owner_distance_m"] == 0.79
    assert out["max_owner_distance_m"] == 2.0
    assert out["median_margin_m"] == 0.5
    assert out["mean_margin_m"] == 2.01
    assert out["min_margin_m"] == 0.3
    assert out["contested_frames"] == 20
    assert out["contested_share_of_owned_pct"] == 57.1
    assert out["contested_by_opponent"] == 15
    assert out["contested_by_opponent_share_of_owned_pct"] == 42.9
    assert out["contested_by_teammate"] == 5
    assert out["contested_unknown_team"] == 0
    assert out["owner_frames_without_runner_up"] == 0
    assert out["near_cutoff_frames"] == 5
    assert out["near_cutoff_share_of_owned_pct"] == 14.3
    assert out["distinct_owner_tracks"] == 4
    assert out["max_owned_frames_per_track"] == 15
    assert out["owner_changes"] == 3
    assert out["ownership_spells"] == 5
    assert out["median_spell_frames"] == 5.0
    assert out["mean_spell_frames"] == 7.0
    assert out["max_spell_frames"] == 10
    assert out["median_spell_duration_s"] == 2.0
    assert out["mean_spell_duration_s"] == 3.0
    assert out["max_spell_duration_s"] == 4.5
    assert out["stable_spells"] == 5
    assert out["stable_share_of_spells_pct"] == 100.0
    assert out["small_sample"] is False
    assert "does not prove" in out["note"]
    assert "exactly 2.2" in out["note"]
    assert "not a touch" in out["note"]
    assert "small sample" in out["note"]


def test_ball_ownership_margin_audit_edges():
    from app import ball_ownership_margin_audit
    # Exclusions are counted, never guessed, and an
    # unusable frame breaks an ownership spell. Frame
    # at t 0: nearest exactly 2.2 m from the ball, so
    # no owner, the strict pass detection rule. Frame
    # at t 0.5: owner at 2.19 m, near the cutoff,
    # runner up at 2.69 m, margin exactly 0.5,
    # contested by an opponent. Frame at t 1.0: two
    # players tied 1 m from the ball, the one stored
    # first owns, margin 0, contested by an opponent.
    # Then a non dict frame, then t 1.5 where the same
    # owner returns but starts a new spell, with a
    # duplicate entry for the owner sitting on the ball
    # that must not replace the first stored entry, an
    # entry with no track id, an entry with an unusable
    # position, and bool and string team values counted
    # as unknown. Then a no ball frame, a bad ball
    # frame, a lone unknown team owner with no runner
    # up, a bad players frame, a bad t frame, and an
    # empty players frame with a usable ball.
    frames = [
        {"t": 0.0, "ball": [50, 34], "players": [
            {"track": 1, "team": 0, "pos": [52.2, 34]},
            {"track": 2, "team": 1, "pos": [60, 34]}]},
        {"t": 0.5, "ball": [50, 34], "players": [
            {"track": 1, "team": 0, "pos": [52.19, 34]},
            {"track": 2, "team": 1, "pos": [52.69, 34]}]},
        {"t": 1.0, "ball": [50, 34], "players": [
            {"track": 3, "team": 1, "pos": [49, 34]},
            {"track": 1, "team": 0, "pos": [51, 34]}]},
        "junk",
        {"t": 1.5, "ball": [50, 34], "players": [
            {"track": 3, "team": 1, "pos": [49, 34]},
            {"track": 3, "team": 1, "pos": [50, 34]},
            {"track": 4, "team": 1, "pos": [49, 35.4]},
            {"pos": [50, 34]},
            {"track": 9, "team": 0, "pos": "junk"},
            {"track": 5, "team": True, "pos": [20, 34]},
            {"track": 6, "team": "0", "pos": [80, 34]}]},
        {"t": 2.0, "ball": None, "players": [
            {"track": 1, "team": 0, "pos": [50, 34]}]},
        {"t": 2.5, "ball": "junk", "players": [
            {"track": 1, "team": 0, "pos": [50, 34]}]},
        {"t": 3.0, "ball": [50, 34], "players": [
            {"track": 7, "team": 7, "pos": [50, 34]}]},
        {"t": 3.5, "players": "junk"},
        {"t": None, "players": []},
        {"t": 4.0, "ball": [50, 34], "players": []},
    ]
    out = ball_ownership_margin_audit(frames)
    assert out["frames_total"] == 11
    assert out["usable_frames"] == 8
    assert out["unusable_frames_excluded"] == 3
    assert out["frames_bad_players"] == 1
    assert out["frames_bad_time"] == 1
    assert out["frames_no_ball"] == 1
    assert out["frames_bad_ball"] == 1
    assert out["frames_ball_no_owner"] == 2
    assert out["player_entries"] == 14
    assert out["invalid_track_entries"] == 1
    assert out["invalid_position_entries"] == 1
    assert out["unknown_team_entries"] == 3
    assert out["duplicate_track_entries"] == 1
    assert out["frames_with_duplicate_track"] == 1
    assert out["appearances"] == 13
    assert out["owned_frames"] == 4
    assert out["owned_share_pct"] == 50.0
    assert out["owned_team0"] == 1
    assert out["owned_team1"] == 2
    assert out["owned_unknown_team"] == 1
    assert out["median_owner_distance_m"] == 1.0
    assert out["mean_owner_distance_m"] == 1.05
    assert out["max_owner_distance_m"] == 2.19
    assert out["median_margin_m"] == 0.5
    assert out["mean_margin_m"] == 0.41
    assert out["min_margin_m"] == 0.0
    assert out["contested_frames"] == 2
    assert out["contested_share_of_owned_pct"] == 50.0
    assert out["contested_by_opponent"] == 2
    assert out["contested_by_teammate"] == 0
    assert out["contested_unknown_team"] == 0
    assert out["owner_frames_without_runner_up"] == 1
    assert out["near_cutoff_frames"] == 1
    assert out["near_cutoff_share_of_owned_pct"] == 25.0
    assert out["distinct_owner_tracks"] == 3
    assert out["max_owned_frames_per_track"] == 2
    assert out["owner_changes"] == 1
    assert out["ownership_spells"] == 4
    assert out["median_spell_frames"] == 1.0
    assert out["max_spell_frames"] == 1
    assert out["median_spell_duration_s"] == 0.0
    assert out["stable_spells"] == 0
    assert out["stable_share_of_spells_pct"] == 0.0
    assert out["small_sample"] is True
    # Custom radius and margin honoured at their exact
    # edges: owner at 0.9 m inside a 1.0 m radius and
    # near its cutoff, runner up margin exactly 0.25.
    custom = ball_ownership_margin_audit(
        [{"t": 0.0, "ball": [50, 34], "players": [
            {"track": 1, "team": 0, "pos": [50.9, 34]},
            {"track": 2, "team": 1, "pos": [51.15, 34]}]}],
        owner_radius_m=1.0, contested_margin_m=0.25)
    assert custom["owned_frames"] == 1
    assert custom["contested_frames"] == 1
    assert custom["near_cutoff_frames"] == 1
    # Unusable radius and margin values fall back to
    # defaults, and a margin that cannot fit inside a
    # small custom radius falls back to half of it.
    fallback = ball_ownership_margin_audit(
        [], owner_radius_m="junk", contested_margin_m=-1)
    assert fallback["owner_radius_m"] == 2.2
    assert fallback["contested_margin_m"] == 0.5
    narrow = ball_ownership_margin_audit(
        [], owner_radius_m=0.4)
    assert narrow["owner_radius_m"] == 0.4
    assert narrow["contested_margin_m"] == 0.2


def test_ball_ownership_margin_audit_empty():
    from app import ball_ownership_margin_audit
    # No frames and non list input invent no audit
    # number: shares, distance, margin, and spell stats
    # are unavailable, not zero.
    for empty in (ball_ownership_margin_audit([]),
                  ball_ownership_margin_audit(None),
                  ball_ownership_margin_audit(123),
                  ball_ownership_margin_audit("not frames")):
        assert empty["frames_total"] == 0
        assert empty["usable_frames"] == 0
        assert empty["owned_frames"] == 0
        assert empty["owned_share_pct"] is None
        assert empty["median_owner_distance_m"] is None
        assert empty["median_margin_m"] is None
        assert empty["contested_share_of_owned_pct"] is None
        assert empty["max_owned_frames_per_track"] is None
        assert empty["ownership_spells"] == 0
        assert empty["median_spell_frames"] is None
        assert empty["stable_share_of_spells_pct"] is None
        assert empty["small_sample"] is True
    # All unusable frames are counted by cause and
    # still invent no share.
    no_usable = ball_ownership_margin_audit(
        ["junk", {"t": 0.0, "players": "junk"},
         {"t": None, "players": []}])
    assert no_usable["frames_total"] == 3
    assert no_usable["usable_frames"] == 0
    assert no_usable["unusable_frames_excluded"] == 3
    assert no_usable["frames_bad_players"] == 1
    assert no_usable["frames_bad_time"] == 1
    assert no_usable["owned_share_pct"] is None
    # One usable frame with the ball far from every
    # player has a real zero owned share but unavailable
    # contested and spell stats, because no owner was
    # observed.
    no_owner = ball_ownership_margin_audit([{"t": 0.0,
        "ball": [50, 34],
        "players": [{"track": 1, "team": 0,
                     "pos": [20, 34]}]}])
    assert no_owner["usable_frames"] == 1
    assert no_owner["frames_ball_no_owner"] == 1
    assert no_owner["owned_frames"] == 0
    assert no_owner["owned_share_pct"] == 0.0
    assert no_owner["contested_share_of_owned_pct"] is None
    assert no_owner["median_margin_m"] is None
    assert no_owner["ownership_spells"] == 0
    assert no_owner["median_spell_frames"] is None
    assert no_owner["stable_share_of_spells_pct"] is None


def test_ball_ownership_margin_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end. The
    # demo ball swings around the centre while both
    # simulated shapes sit in their own halves, so in
    # 150 of 151 demo frames nobody is inside the 2.2 m
    # owner radius and pass detection would name no
    # owner at all. The one owned frame has a team 1
    # owner 2.02 m from the ball, near the cutoff, with
    # a 5.91 m margin, so nothing is contested and the
    # single spell is one frame, not stable. That is a
    # scale check on the maths and a reminder that the
    # simulation rarely puts a player on the ball, not
    # a claim about real footage, where an owner inside
    # 2.2 m is the normal case.
    demo = demo_result()
    assert demo["version"] == 57
    assert "ball_ownership_margin_audit" in demo
    audit = demo["ball_ownership_margin_audit"]
    assert audit["frames_total"] == 151
    assert audit["usable_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["frames_no_ball"] == 0
    assert audit["frames_bad_ball"] == 0
    assert audit["frames_ball_no_owner"] == 150
    assert audit["player_entries"] == 3322
    assert audit["appearances"] == 3322
    assert audit["owned_frames"] == 1
    assert audit["owned_share_pct"] == 0.7
    assert audit["owned_team0"] == 0
    assert audit["owned_team1"] == 1
    assert audit["median_owner_distance_m"] == 2.02
    assert audit["max_owner_distance_m"] == 2.02
    assert audit["median_margin_m"] == 5.91
    assert audit["min_margin_m"] == 5.91
    assert audit["contested_frames"] == 0
    assert audit["contested_share_of_owned_pct"] == 0.0
    assert audit["near_cutoff_frames"] == 1
    assert audit["distinct_owner_tracks"] == 1
    assert audit["max_owned_frames_per_track"] == 1
    assert audit["owner_changes"] == 0
    assert audit["ownership_spells"] == 1
    assert audit["median_spell_frames"] == 1.0
    assert audit["stable_spells"] == 0
    assert audit["stable_share_of_spells_pct"] == 0.0
    assert audit["small_sample"] is False


def test_possession_estimate_margin_audit():
    from app import possession_estimate_margin_audit
    # Synthetic hand check. 40 usable frames half a
    # second apart, 4 tracks in every frame, ball fixed
    # at 50, 34, 160 appearances. Frames 0 to 9: track
    # 1 (team 0) credited at 1.0 m, nearest opponent
    # track 2 (team 1) at 1.4 m, opponent margin 0.4,
    # contested, both teams inside 4 m. Frames 10 to
    # 19: track 2 credited at 3.0 m, loose because it
    # is at least 2.2 m, nearest opponent track 3
    # (team 0) at 3.5 m, margin exactly 0.5, contested,
    # both teams inside. Frames 20 to 24: track 3
    # credited at 3.8 m, loose and near the 4 m cutoff,
    # opponent 10 m away, margin 6.2. Frames 25 to 29:
    # nearest player 5 m away, beyond the radius, no
    # credit. Frames 30 to 34: track 4 (team 1)
    # credited at 0.5 m, teammate track 2 runner up at
    # 0.8 m but nearest opponent track 1 at 2.0 m,
    # opponent margin 1.5, not contested, both teams
    # inside. Frames 35 to 39: track 1 credited at
    # exactly 2.2 m, loose because pass detection needs
    # strictly inside 2.2 m, opponent 10 m away, margin
    # 7.8. Credited frames 35 of 40, 87.5 percent, 20
    # team 0 and 15 team 1, so team 0 holds 57.1
    # percent of credited frames and team 1 holds
    # 42.9. Contested frames 20, 57.1 percent of
    # credited, 10 credited to each team, so flipping
    # every contested frame moves the team 0 share
    # between 10 over 35, 28.6 percent, and 30 over 35,
    # 85.7 percent. Credited distances are 0.5 five
    # times, 1.0 ten, 2.2 five, 3.0 ten, 3.8 five, so
    # median 2.2, mean 72.5 over 35 stored rounded
    # 2.07, largest 3.8. Opponent margins are 0.4 ten
    # times, 0.5 ten, 1.5 five, 6.2 five, 7.8 five, so
    # median 0.5, mean 86.5 over 35 stored rounded
    # 2.47, smallest 0.4. Loose frames 20, 57.1
    # percent of credited, near cutoff 5, 14.3 percent,
    # both teams inside 25, 71.4 percent. Spells by
    # credited team are 10, 10, 5, 5, and 5 frames,
    # median 5, mean 7.0, longest 10, durations 4.5,
    # 4.5, 2.0, 2.0, and 2.0 s, median 2.0, mean 3.0,
    # longest 4.5, team changes 3 because the beyond
    # radius stretch breaks the chain.
    frames = []
    for i in range(40):
        if i < 10:
            pos = {1: (0, 51, 34), 2: (1, 51.4, 34),
                   3: (0, 20, 34), 4: (1, 80, 34)}
        elif i < 20:
            pos = {1: (0, 20, 30), 2: (1, 53, 34),
                   3: (0, 53.5, 34), 4: (1, 80, 34)}
        elif i < 25:
            pos = {1: (0, 20, 30), 2: (1, 60, 34),
                   3: (0, 53.8, 34), 4: (1, 80, 30)}
        elif i < 30:
            pos = {1: (0, 45, 34), 2: (1, 80, 30),
                   3: (0, 20, 30), 4: (1, 80, 40)}
        elif i < 35:
            pos = {1: (0, 52, 34), 2: (1, 50, 34.8),
                   3: (0, 20, 40), 4: (1, 50, 34.5)}
        else:
            pos = {1: (0, 52.2, 34), 2: (1, 60, 34),
                   3: (0, 20, 30), 4: (1, 80, 34)}
        frames.append({
            "t": i * 0.5, "ball": [50, 34],
            "players": [{"track": k, "team": v[0],
                         "pos": [v[1], v[2]]}
                        for k, v in pos.items()]})
    out = possession_estimate_margin_audit(frames)
    assert out["credit_radius_m"] == 4.0
    assert out["contested_margin_m"] == 0.5
    assert out["owner_radius_m"] == 2.2
    assert out["frames_total"] == 40
    assert out["usable_frames"] == 40
    assert out["unusable_frames_excluded"] == 0
    assert out["frames_no_ball"] == 0
    assert out["frames_bad_ball"] == 0
    assert out["frames_ball_no_appearance"] == 0
    assert out["frames_ball_beyond_radius"] == 5
    assert out["frames_blocked_unknown_team"] == 0
    assert out["player_entries"] == 160
    assert out["appearances"] == 160
    assert out["credited_frames"] == 35
    assert out["credited_share_pct"] == 87.5
    assert out["credited_team0"] == 20
    assert out["credited_team1"] == 15
    assert out["team0_share_of_credited_pct"] == 57.1
    assert out["team1_share_of_credited_pct"] == 42.9
    assert out["team0_share_flip_low_pct"] == 28.6
    assert out["team0_share_flip_high_pct"] == 85.7
    assert out["median_credited_distance_m"] == 2.2
    assert out["mean_credited_distance_m"] == 2.07
    assert out["max_credited_distance_m"] == 3.8
    assert out["median_opponent_margin_m"] == 0.5
    assert out["mean_opponent_margin_m"] == 2.47
    assert out["min_opponent_margin_m"] == 0.4
    assert out["contested_frames"] == 20
    assert out["contested_share_of_credited_pct"] == 57.1
    assert out["contested_team0"] == 10
    assert out["contested_team1"] == 10
    assert out["credited_without_opponent"] == 0
    assert out["loose_frames"] == 20
    assert out["loose_share_of_credited_pct"] == 57.1
    assert out["near_cutoff_frames"] == 5
    assert out["near_cutoff_share_of_credited_pct"] == 14.3
    assert out["both_teams_inside_frames"] == 25
    assert out["both_teams_inside_share_of_credited_pct"] == 71.4
    assert out["team_changes"] == 3
    assert out["possession_spells"] == 5
    assert out["median_spell_frames"] == 5.0
    assert out["mean_spell_frames"] == 7.0
    assert out["max_spell_frames"] == 10
    assert out["median_spell_duration_s"] == 2.0
    assert out["mean_spell_duration_s"] == 3.0
    assert out["max_spell_duration_s"] == 4.5
    assert out["small_sample"] is False
    assert "does not prove" in out["note"]
    assert "exactly" in out["note"] and "4 m" in out["note"]
    assert "not" in out["note"] and "control" in out["note"]
    assert "not a" in out["note"]
    assert "confidence interval" in out["note"]
    assert "small sample" in out["note"]


def test_possession_estimate_margin_audit_edges():
    from app import possession_estimate_margin_audit
    # Exclusions are counted, never guessed, and an
    # unusable frame breaks a possession spell. Frame
    # at t 0: nearest exactly 4.0 m from the ball, so
    # no credit, the strict possession rule. Frame at
    # t 0.5: credited at 3.99 m, loose and near the
    # cutoff, opponent at 4.49 m, margin exactly 0.5,
    # contested, opponent outside the radius so not
    # both teams inside. Frame at t 1.0: two opponents
    # tied 1 m from the ball, the one stored first
    # (team 1) is credited, margin 0, contested. Then
    # a non dict frame, then t 1.5 where team 1 is
    # credited again but starts a new spell, with a
    # duplicate entry for the credited track sitting
    # on the ball that must not replace the first
    # stored entry, an entry with no track id, an entry
    # with an unusable position, and bool and string
    # team values counted as unknown. Then a frame
    # where an unknown team player nearest the ball
    # blocks the credit despite a known team player
    # next nearest inside 4 m, a no ball frame, a bad
    # ball frame, a lone known team credit with no
    # opponent appearance (the t 1.5 credit also has
    # no known opponent, only unknown team entries), a bad players frame, a bad
    # t frame, and an empty players frame with a
    # usable ball.
    frames = [
        {"t": 0.0, "ball": [50, 34], "players": [
            {"track": 1, "team": 0, "pos": [54, 34]},
            {"track": 2, "team": 1, "pos": [60, 34]}]},
        {"t": 0.5, "ball": [50, 34], "players": [
            {"track": 1, "team": 0, "pos": [53.99, 34]},
            {"track": 2, "team": 1, "pos": [54.49, 34]}]},
        {"t": 1.0, "ball": [50, 34], "players": [
            {"track": 3, "team": 1, "pos": [49, 34]},
            {"track": 1, "team": 0, "pos": [51, 34]}]},
        "junk",
        {"t": 1.5, "ball": [50, 34], "players": [
            {"track": 3, "team": 1, "pos": [49, 34]},
            {"track": 3, "team": 1, "pos": [50, 34]},
            {"track": 4, "team": 1, "pos": [49, 35.4]},
            {"pos": [50, 34]},
            {"track": 9, "team": 0, "pos": "junk"},
            {"track": 5, "team": True, "pos": [20, 34]},
            {"track": 6, "team": "0", "pos": [80, 34]}]},
        {"t": 2.0, "ball": [50, 34], "players": [
            {"track": 7, "team": 7, "pos": [50.5, 34]},
            {"track": 1, "team": 0, "pos": [51, 34]}]},
        {"t": 2.5, "ball": None, "players": [
            {"track": 1, "team": 0, "pos": [50, 34]}]},
        {"t": 3.0, "ball": "junk", "players": [
            {"track": 1, "team": 0, "pos": [50, 34]}]},
        {"t": 3.5, "ball": [50, 34], "players": [
            {"track": 8, "team": 0, "pos": [50, 34]}]},
        {"t": 4.0, "players": "junk"},
        {"t": None, "players": []},
        {"t": 4.5, "ball": [50, 34], "players": []},
    ]
    out = possession_estimate_margin_audit(frames)
    assert out["frames_total"] == 12
    assert out["usable_frames"] == 9
    assert out["unusable_frames_excluded"] == 3
    assert out["frames_bad_players"] == 1
    assert out["frames_bad_time"] == 1
    assert out["frames_no_ball"] == 1
    assert out["frames_bad_ball"] == 1
    assert out["frames_ball_no_appearance"] == 1
    assert out["frames_ball_beyond_radius"] == 1
    assert out["frames_blocked_unknown_team"] == 1
    assert out["player_entries"] == 16
    assert out["invalid_track_entries"] == 1
    assert out["invalid_position_entries"] == 1
    assert out["unknown_team_entries"] == 3
    assert out["duplicate_track_entries"] == 1
    assert out["frames_with_duplicate_track"] == 1
    assert out["appearances"] == 15
    assert out["credited_frames"] == 4
    assert out["credited_share_pct"] == 44.4
    assert out["credited_team0"] == 2
    assert out["credited_team1"] == 2
    assert out["team0_share_of_credited_pct"] == 50.0
    assert out["team1_share_of_credited_pct"] == 50.0
    assert out["team0_share_flip_low_pct"] == 25.0
    assert out["team0_share_flip_high_pct"] == 75.0
    assert out["median_credited_distance_m"] == 1.0
    assert out["mean_credited_distance_m"] == 1.5
    assert out["max_credited_distance_m"] == 3.99
    assert out["median_opponent_margin_m"] == 0.25
    assert out["mean_opponent_margin_m"] == 0.25
    assert out["min_opponent_margin_m"] == 0.0
    assert out["contested_frames"] == 2
    assert out["contested_share_of_credited_pct"] == 50.0
    assert out["contested_team0"] == 1
    assert out["contested_team1"] == 1
    assert out["credited_without_opponent"] == 2
    assert out["loose_frames"] == 1
    assert out["loose_share_of_credited_pct"] == 25.0
    assert out["near_cutoff_frames"] == 1
    assert out["both_teams_inside_frames"] == 1
    assert out["both_teams_inside_share_of_credited_pct"] == 25.0
    assert out["team_changes"] == 1
    assert out["possession_spells"] == 4
    assert out["median_spell_frames"] == 1.0
    assert out["max_spell_frames"] == 1
    assert out["median_spell_duration_s"] == 0.0
    assert out["small_sample"] is True
    # Custom radii and margin honoured at their exact
    # edges: credited at 0.9 m inside a 1.0 m credit
    # radius, loose against a 0.8 m owner radius, near
    # the cutoff, opponent margin exactly 0.25.
    custom = possession_estimate_margin_audit(
        [{"t": 0.0, "ball": [50, 34], "players": [
            {"track": 1, "team": 0, "pos": [50.9, 34]},
            {"track": 2, "team": 1, "pos": [51.15, 34]}]}],
        credit_radius_m=1.0, contested_margin_m=0.25,
        owner_radius_m=0.8)
    assert custom["credited_frames"] == 1
    assert custom["contested_frames"] == 1
    assert custom["loose_frames"] == 1
    assert custom["near_cutoff_frames"] == 1
    # Unusable radius and margin values fall back to
    # defaults, and values that cannot fit inside a
    # small custom credit radius fall back to half
    # of it.
    fallback = possession_estimate_margin_audit(
        [], credit_radius_m="junk", contested_margin_m=-1,
        owner_radius_m="junk")
    assert fallback["credit_radius_m"] == 4.0
    assert fallback["contested_margin_m"] == 0.5
    assert fallback["owner_radius_m"] == 2.2
    narrow = possession_estimate_margin_audit(
        [], credit_radius_m=0.4)
    assert narrow["credit_radius_m"] == 0.4
    assert narrow["contested_margin_m"] == 0.2
    assert narrow["owner_radius_m"] == 0.2


def test_possession_estimate_margin_audit_empty():
    from app import possession_estimate_margin_audit
    # No frames and non list input invent no audit
    # number: shares, distance, margin, flip range,
    # and spell stats are unavailable, not zero, and
    # never the 50 and 50 the headline estimate shows
    # when nothing is credited.
    for empty in (possession_estimate_margin_audit([]),
                  possession_estimate_margin_audit(None),
                  possession_estimate_margin_audit(123),
                  possession_estimate_margin_audit(
                      "not frames")):
        assert empty["frames_total"] == 0
        assert empty["usable_frames"] == 0
        assert empty["credited_frames"] == 0
        assert empty["credited_share_pct"] is None
        assert empty["team0_share_of_credited_pct"] is None
        assert empty["team0_share_flip_low_pct"] is None
        assert empty["team0_share_flip_high_pct"] is None
        assert empty["median_credited_distance_m"] is None
        assert empty["median_opponent_margin_m"] is None
        assert empty["contested_share_of_credited_pct"] is None
        assert empty["possession_spells"] == 0
        assert empty["median_spell_frames"] is None
        assert empty["small_sample"] is True
    # All unusable frames are counted by cause and
    # still invent no share.
    no_usable = possession_estimate_margin_audit(
        ["junk", {"t": 0.0, "players": "junk"},
         {"t": None, "players": []}])
    assert no_usable["frames_total"] == 3
    assert no_usable["usable_frames"] == 0
    assert no_usable["unusable_frames_excluded"] == 3
    assert no_usable["frames_bad_players"] == 1
    assert no_usable["frames_bad_time"] == 1
    assert no_usable["credited_share_pct"] is None
    # One usable frame with the ball far from every
    # player has a real zero credited share but
    # unavailable team shares and flip range, because
    # no credit was observed.
    no_credit = possession_estimate_margin_audit(
        [{"t": 0.0, "ball": [50, 34],
          "players": [{"track": 1, "team": 0,
                       "pos": [20, 34]}]}])
    assert no_credit["usable_frames"] == 1
    assert no_credit["frames_ball_beyond_radius"] == 1
    assert no_credit["credited_frames"] == 0
    assert no_credit["credited_share_pct"] == 0.0
    assert no_credit["team0_share_of_credited_pct"] is None
    assert no_credit["team0_share_flip_low_pct"] is None
    assert no_credit["contested_share_of_credited_pct"] is None
    assert no_credit["median_opponent_margin_m"] is None
    assert no_credit["possession_spells"] == 0
    assert no_credit["median_spell_frames"] is None


def test_possession_estimate_margin_audit_demo():
    from app import demo_result
    # The demo result carries the audit end to end and
    # its credited shares match the headline possession
    # estimate. The demo ball swings around the centre
    # while both simulated shapes sit in their own
    # halves, so only 12 of 151 demo frames credit any
    # team at all, 3 to team 0 and 9 to team 1, the
    # 25 and 75 percent headline split, and 11 of
    # those 12 credits are loose, at least 2.2 m from
    # the ball, with 5 near the 4 m cutoff. No credited
    # frame is contested and no opponent is inside the
    # radius in a credited frame, so the flip range
    # has zero width at 25 percent even though the
    # share rests on 12 loose credits. That is a scale
    # check on the maths and a reminder that the
    # simulation rarely puts a player near the ball,
    # not a claim about real footage, where a player
    # inside 4 m is the normal case.
    demo = demo_result()
    assert demo["version"] == 57
    assert "possession_estimate_margin_audit" in demo
    audit = demo["possession_estimate_margin_audit"]
    assert audit["frames_total"] == 151
    assert audit["usable_frames"] == 151
    assert audit["unusable_frames_excluded"] == 0
    assert audit["frames_no_ball"] == 0
    assert audit["frames_bad_ball"] == 0
    assert audit["frames_ball_no_appearance"] == 0
    assert audit["frames_ball_beyond_radius"] == 139
    assert audit["frames_blocked_unknown_team"] == 0
    assert audit["player_entries"] == 3322
    assert audit["appearances"] == 3322
    assert audit["credited_frames"] == 12
    assert audit["credited_share_pct"] == 7.9
    assert audit["credited_team0"] == 3
    assert audit["credited_team1"] == 9
    assert audit["team0_share_of_credited_pct"] == 25.0
    assert audit["team1_share_of_credited_pct"] == 75.0
    assert [t["possession_est_pct"]
            for t in demo["teams"]] == [25.0, 75.0]
    assert audit["team0_share_flip_low_pct"] == 25.0
    assert audit["team0_share_flip_high_pct"] == 25.0
    assert audit["median_credited_distance_m"] == 3.31
    assert audit["mean_credited_distance_m"] == 3.14
    assert audit["max_credited_distance_m"] == 3.96
    assert audit["median_opponent_margin_m"] == 4.47
    assert audit["mean_opponent_margin_m"] == 4.81
    assert audit["min_opponent_margin_m"] == 2.42
    assert audit["contested_frames"] == 0
    assert audit["contested_share_of_credited_pct"] == 0.0
    assert audit["credited_without_opponent"] == 0
    assert audit["loose_frames"] == 11
    assert audit["loose_share_of_credited_pct"] == 91.7
    assert audit["near_cutoff_frames"] == 5
    assert audit["near_cutoff_share_of_credited_pct"] == 41.7
    assert audit["both_teams_inside_frames"] == 0
    assert audit["team_changes"] == 0
    assert audit["possession_spells"] == 3
    assert audit["median_spell_frames"] == 4.0
    assert audit["mean_spell_frames"] == 4.0
    assert audit["max_spell_frames"] == 5
    assert audit["median_spell_duration_s"] == 0.6
    assert audit["mean_spell_duration_s"] == 0.6
    assert audit["max_spell_duration_s"] == 0.8
    assert audit["small_sample"] is False
