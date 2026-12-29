import pytest
from siteyes import db, flow
from siteyes.flow import Refused, act
from conftest import four

def walk(ws, sid):
    act(ws, sid, "crm", "ask"); four(sid)
    act(ws, sid, "engineer", "finish", finished=db.day(-1))
    act(ws, sid, "architect", "certify", number="AC-042", file="cert")
    act(ws, sid, "vp", "approve")
    return act(ws, sid, "crm", "raise")

def test_whole_flow_with_history(ws, sid):
    assert walk(ws, sid)["status"] == "raised"
    assert [h["action"] for h in db.rows("SELECT action FROM history ORDER BY id")] == ["added", "ask", "finish", "certify", "approve", "raise"]

def test_no_step_can_be_skipped(ws, sid):
    for role, action, data in (("engineer", "finish", {"finished": db.day(0)}), ("architect", "certify", {"number": "1", "file": "x"}),
                               ("vp", "approve", {}), ("crm", "raise", {})):
        with pytest.raises(Refused):
            act(ws, sid, role, action, **data)
    assert flow.stage(ws, sid)["status"] == "draft"

def test_wrong_person_and_agent_are_refused(ws, sid):
    act(ws, sid, "crm", "ask"); four(sid); act(ws, sid, "engineer", "finish", finished=db.day(0))
    for role in ("engineer", "vp", "crm", "sales", "siteyes"):
        with pytest.raises(Refused):
            act(ws, sid, role, "certify", number="1", file="x")
    act(ws, sid, "architect", "certify", number="1", file="x")
    for role in ("engineer", "architect", "crm", "sales", "siteyes"):
        with pytest.raises(Refused):
            act(ws, sid, role, "approve")
    with pytest.raises(Refused):
        act(ws, sid, "architect", "send_back", why="late thought")
    act(ws, sid, "vp", "approve")
    for role in ("siteyes", "sales", "vp"):
        with pytest.raises(Refused):
            act(ws, sid, role, "raise")

def test_second_tap_does_nothing(ws, sid):
    walk(ws, sid)
    with pytest.raises(Refused):
        act(ws, sid, "crm", "raise")
    assert len(db.rows("SELECT 1 FROM history WHERE action='raise'")) == 1

def test_photos_and_dates_are_checked(ws, sid):
    act(ws, sid, "crm", "ask")
    with pytest.raises(Refused, match="4 photos"):
        act(ws, sid, "engineer", "finish", finished=db.day(0))
    four(sid)
    for bad in (db.day(1), "soon", None):
        with pytest.raises(Refused):
            act(ws, sid, "engineer", "finish", finished=bad)
    with pytest.raises(Refused):
        act(ws, sid, "engineer", "delay", plan=db.day(-1))

def test_send_back_needs_new_photos(ws, sid):
    act(ws, sid, "crm", "ask"); four(sid); act(ws, sid, "engineer", "finish", finished=db.day(0))
    s = act(ws, sid, "architect", "send_back", why="Photos not clear")
    assert (s["status"], s["sent_back"], s["finished"]) == ("engineer", "Photos not clear", None)
    with pytest.raises(Refused, match="4 photos"):
        act(ws, sid, "engineer", "finish", finished=db.day(0))

def test_one_workspace_cannot_touch_another(ws, sid):
    other = flow.new_workspace("Rival Homes")
    for action in ("ask", "plan", "lock"):
        with pytest.raises(Refused, match="not found"):
            act(other, sid, "crm", action, plan=db.day(9), locked=True)
    assert flow.people(other, "engineer") == []
    assert flow.stage(ws, sid)["status"] == "draft"

def test_same_stage_twice_is_refused_but_other_workspace_may_have_it(ws, sid):
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        flow.add_stage(ws, "b", "7th Floor Slab", db.day(9))
    flow.add_stage(flow.new_workspace("Rival Homes"), "B", "7th floor slab", db.day(9))

def test_engineer_for_the_right_tower(ws):
    c = flow.add_person(ws, "Imran", "engineer", "C")
    assert [p["id"] for p in flow.people(ws, "engineer", "c")] == [c]
    assert flow.people(ws, "engineer", "B")[0]["name"] == "Ravi"
