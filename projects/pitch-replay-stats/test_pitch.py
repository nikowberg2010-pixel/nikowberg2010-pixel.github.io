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
