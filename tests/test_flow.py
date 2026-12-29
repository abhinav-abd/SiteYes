import sqlite3
import pytest
from siteyes import db, flow
from siteyes.flow import Refused, act
from conftest import four

def walk(ws, sid):
    act(ws, sid, "crm", "ask"); four(sid)
    act(ws, sid, "siteyes", "finish", finished=db.day(-1))
    return act(ws, sid, "crm", "raise")

def test_whole_flow_with_history(ws, sid):
    assert walk(ws, sid)["status"] == "raised"
    assert [h["action"] for h in db.rows("SELECT action FROM history ORDER BY id")] == ["added", "ask", "finish", "raise"]

def test_no_step_can_be_skipped(ws, sid):
    for role, action, data in (("siteyes", "finish", {"finished": db.day(0)}), ("crm", "raise", {}), ("crm", "send_back", {"why": "x"})):
        with pytest.raises(Refused): act(ws, sid, role, action, **data)
    assert flow.stage(ws, sid)["status"] == "draft"

def test_only_the_crm_team_raises_and_nobody_skips_the_proof(ws, sid):
    act(ws, sid, "crm", "ask"); four(sid)
    for role in ("crm", "sales", "manager"):
        with pytest.raises(Refused): act(ws, sid, role, "finish", finished=db.day(0))
    act(ws, sid, "siteyes", "finish", finished=db.day(0))
    for role in ("siteyes", "sales", "manager"):
        with pytest.raises(Refused): act(ws, sid, role, "raise")

def test_second_tap_does_nothing(ws, sid):
    walk(ws, sid)
    with pytest.raises(Refused): act(ws, sid, "crm", "raise")
    assert len(db.rows("SELECT 1 FROM history WHERE action='raise'")) == 1

def test_photos_certificate_and_dates_are_checked(ws, sid):
    act(ws, sid, "crm", "ask")
    with pytest.raises(Refused, match="4 photos"): act(ws, sid, "siteyes", "finish", finished=db.day(0))
    four(sid, cert=False)
    with pytest.raises(Refused, match="certificate"): act(ws, sid, "siteyes", "finish", finished=db.day(0))
    db.run("UPDATE stages SET cert_file='x'")
    for bad in (db.day(1), "soon", None):
        with pytest.raises(Refused): act(ws, sid, "siteyes", "finish", finished=bad)
    with pytest.raises(Refused): act(ws, sid, "siteyes", "delay", plan=db.day(-1))

def test_send_back_needs_new_proof_and_drops_the_old_file(ws, sid):
    act(ws, sid, "crm", "ask"); four(sid); act(ws, sid, "siteyes", "finish", finished=db.day(0))
    (db.folder() / "photos" / "c.pdf").write_bytes(b"x")
    s = act(ws, sid, "crm", "send_back", why="Photos not clear")
    assert (s["status"], s["sent_back"], s["finished"], s["cert_file"]) == ("manager", "Photos not clear", None, None)
    assert not (db.folder() / "photos" / "c.pdf").exists()
    with pytest.raises(Refused, match="4 photos"): act(ws, sid, "siteyes", "finish", finished=db.day(0))

def test_one_workspace_cannot_touch_another(ws, sid):
    other = flow.new_workspace("Rival Homes")
    for action in ("ask", "plan", "lock"):
        with pytest.raises(Refused, match="not found"): act(other, sid, "crm", action, plan=db.day(9), locked=True)
    assert flow.people(other, "manager") == [] and flow.stage(ws, sid)["status"] == "draft"

def test_same_stage_twice_is_refused_but_other_workspace_may_have_it(ws, sid):
    with pytest.raises(sqlite3.IntegrityError): flow.add_stage(ws, "b", "7th Floor Slab", db.day(9))
    flow.add_stage(flow.new_workspace("Rival Homes"), "B", "7th floor slab", db.day(9))

def test_project_manager_for_the_right_tower(ws):
    c = flow.add_person(ws, "Imran", "manager", "C")
    assert [p["id"] for p in flow.people(ws, "manager", "c")] == [c]
    assert flow.people(ws, "manager", "B")[0]["name"] == "Dev"

def test_a_database_from_the_old_version_still_opens(ws, sid):
    db.run("INSERT INTO people(ws,name,role) VALUES(?,'Ravi','engineer')", ws)
    db.run("UPDATE stages SET status='vp', due=?", db.day(0))
    for t, c in (("stages", "quiet_since"), ("people", "phone")): db.run(f"ALTER TABLE {t} DROP COLUMN {c}")
    db.init()
    s = flow.stage(ws, sid); assert s["status"] == "manager" and s["quiet_since"]
    assert {p["role"] for p in db.rows("SELECT role FROM people")} == {"crm", "manager", "sales"}
