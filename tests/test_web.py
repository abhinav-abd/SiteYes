import io
import pytest
from siteyes import agent, calls, db, flow, talk
from siteyes.web import create_app

@pytest.fixture
def app(): return create_app()

class Visitor:
    def __init__(self, app): self.c = app.test_client()
    def post(self, path, **body): return self.c.post("/api/" + path, json=body, headers={"X-SiteYes": "1"})
    def ok(self, path, **body):
        r = self.post(path, **body); assert r.status_code == 200, r.json
        return r.json
    def item(self, d, name): return next(i for i in d["items"] if name in i["m"])

@pytest.fixture
def v(app):
    v = Visitor(app); v.first = v.ok("sample"); return v

def test_pages_open(app):
    c = app.test_client()
    for path, words in (("/", b"Now ask for the money"), ("/sample", b"/static/app.js?v="), ("/healthz", b"ok"), ("/static/app.js", b"use strict")):
        r = c.get(path); assert r.status_code == 200 and words in r.data
    assert "default-src 'self'" in c.get("/").headers["Content-Security-Policy"]

def test_visitor_takes_a_sample_stage_to_ready_for_demand(v):
    nine, pm, crm = v.item(v.first, "3rd floor")["id"], {"as": "manager"}, {"as": "crm"}
    v.ok("act", stage=nine, action="ask", **crm)
    d = v.ok("reply", stage=nine, text="ho gaya, kal cast hua", photos=4, **pm); assert "Which flats" in d["chats"]["manager"][-1]["text"] and ["301", "u-301"] in d["chats"]["quick"]["buttons"]
    d = v.ok("tap", stage=nine, what="u-all", **pm)
    assert v.item(d, "3rd")["st"] == "manager" and "certificate" in d["chats"]["manager"][-1]["text"]
    d = v.ok("reply", stage=nine, text="certificate AC-050", cert=True, **pm)
    assert v.item(d, "3rd")["st"] == "crm" and v.item(d, "3rd")["cert"] == "AC-050"
    d = v.ok("act", stage=nine, action="raise", **crm); assert v.item(d, "3rd")["st"] == "raised"
    d = v.ok("act", stage=nine, action="unraise", **crm); assert v.item(d, "3rd")["st"] == "crm"
    d = v.ok("act", stage=nine, action="send_back", why="Photos not clear", **crm)
    assert v.item(d, "3rd")["st"] == "manager" and "Photos not clear" in d["chats"]["manager"][-1]["text"]

def test_a_call_is_logged_on_the_website(v, monkeypatch):
    four = v.item(v.first, "4th floor"); assert four["alert"] and four["pm"] == "Dev"
    assert v.post("call", stage=four["id"], text="x", **{"as": "manager"}).status_code == 409 and v.post("call", stage=four["id"], text=" ").status_code == 409
    got = v.item(v.ok("call", stage=four["id"], text="material late, 3 more days"), "4th")
    assert got["st"] == "planned" and got["plan"] == db.day(3) and got["calls"][0]["summary"] and not got["alert"]
    send = lambda name: v.c.post("/api/call", data={"stage": four["id"], "file": (io.BytesIO(b"sound"), name)}, headers={"X-SiteYes": "1"})
    assert "type what was said" in send("a.m4a").json["error"]
    monkeypatch.setenv("SPEECH_KEY", "k"); sent = []
    class Reply:
        def raise_for_status(self): pass
        def json(self): return {"text": "kaam band hai, steel nahi aaya"}
    monkeypatch.setattr(calls.requests, "post", lambda url, **k: sent.append((url, k)) or Reply())
    assert send("a.exe").status_code == 409 and not sent
    got = v.item(send("a.m4a").json, "4th")
    assert got["st"] == "blocked" and got["calls"][0]["voice"] and sent[0][0].endswith("/audio/transcriptions")
    assert not list((db.folder() / "photos").iterdir()), "the recording is not kept"
    def down(*a, **k): raise calls.requests.ConnectionError()
    monkeypatch.setattr(calls.requests, "post", down); assert "could not turn" in send("a.m4a").json["error"]

def test_sales_can_log_a_call_and_undo_it(v):
    four = v.item(v.first, "4th floor"); sales = {"as": "sales"}; assert four["moved"]["kind"] == "drawings" and four["log"]
    got = v.item(v.ok("call", stage=four["id"], text="labour short, 3 more days", **sales), "4th")
    assert got["undo"] and got["moved"]["n"] == 2 and got["calls"][0]["who"] == "Sales"
    back = v.item(v.ok("call/undo", stage=four["id"], **sales), "4th")
    assert back["alert"] and back["plan"] == four["plan"] and back["moved"] == four["moved"] and not back["calls"]
    assert v.post("call/undo", stage=four["id"], **sales).status_code == 409
    assert v.post("act", stage=four["id"], action="ask", **sales).status_code == 409

def test_feedback_is_kept_after_a_sample_is_deleted(v):
    assert not v.first["me"]["told"] and v.post("feedback", text=" ").status_code == 409
    assert v.ok("feedback", text="Show buyer names")["me"]["told"]
    db.run("UPDATE workspaces SET created_at='2020-01-01'"); flow.drop_old_samples()
    assert db.row("SELECT ws, text FROM feedback") == {"ws": None, "text": "Show buyer names"}

def test_unused_files_are_swept_after_a_day(ws, sid):
    import os
    folder = db.folder() / "photos"
    for n in ("old.jpg", "new.jpg", "used.jpg"): (folder / n).write_bytes(b"x")
    db.run("INSERT INTO photos(stage_id,round,file_id,name) VALUES(?,1,'f','used.jpg')", sid)
    for n in ("old.jpg", "used.jpg"): os.utime(folder / n, (1, 1))
    flow.sweep(); assert sorted(f.name for f in folder.iterdir()) == ["new.jpg", "used.jpg"]

def test_ai_summary_is_used_checked_and_falls_back(v, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake"); sid = v.item(v.first, "4th floor")["id"]; seen = []
    def say(answer): monkeypatch.setattr(agent, "call", lambda m, system=None, tool=None: seen.append((system, tool)) or answer)
    say({"summary": "Drawings are late. New date given.", "action": "move_date", "date": db.day(6)})
    got = v.item(v.ok("call", stage=sid, text="long talk"), "4th"); assert got["plan"] == db.day(6) and got["calls"][0]["summary"].startswith("Drawings are late")
    assert seen[0][1]["name"] == "log_call"
    for bad in ({"summary": "ok", "action": "raise"}, {"summary": "ok", "action": "move_date", "date": "2001-01-01"}, {"action": "none"}):
        say(bad); got = v.item(v.ok("call", stage=sid, text="nothing new"), "4th"); assert got["st"] == "planned" and got["calls"][0]["summary"] == "nothing new"

def test_roles_are_checked_in_the_sample_too(v):
    b = v.item(v.first, "7th floor")["id"]
    for action, who in (("finish", "crm"), ("raise", "sales"), ("raise", "manager")): assert v.post("act", stage=b, action=action, **{"as": who}).status_code == 409

def test_visitors_are_kept_apart(app, v):
    other = Visitor(app); other.ok("sample")
    mine = v.first["items"][0]["id"]
    for path, body in (("act", {"action": "raise"}), ("call", {"text": "x"}), ("reply", {"text": "x", "as": "manager"}), ("tap", {"what": "when", "as": "manager"})):
        assert other.post(path, stage=mine, **body).status_code == 409
    assert mine not in [i["id"] for i in other.c.get("/api/state").json["items"]]
    assert app.test_client().get("/api/state").status_code == 401

def test_other_sites_cannot_post(v):
    assert v.c.post("/api/act", json={"stage": 1, "action": "raise"}).status_code == 403
    assert v.c.post("/api/act", data="x", headers={"X-SiteYes": "1"}).status_code == 403

def test_add_stage_and_its_mistakes(v):
    d = v.ok("stage", tower="Tower D", name="14th floor slab", plan=db.day(30), each=1, flats=24, share=10)
    i = v.item(d, "Tower D, 14th"); assert (i["st"], i["amt"], i["price"], i["share"]) == ("planned", 2.4, 24, 10), "only this stage's share is due"
    for bad in ({"tower": "", "name": "x", "plan": db.day(1)}, {"tower": "D", "name": "14th Floor Slab", "plan": db.day(1)}, {"tower": "E", "name": "x", "plan": "soon"},
                {"tower": "E", "name": "x", "plan": db.day(1), "each": "lots"}, {"tower": "E", "name": "x", "plan": db.day(1), "each": 1, "flats": 1}, {"tower": "E", "name": "x", "plan": db.day(1), "each": 1, "flats": 1, "share": 110}, {"tower": "E", "name": "x", "plan": db.day(1), "flats": -2}):
        assert v.post("stage", **bad).status_code == 409, bad

def test_the_amount_can_be_corrected_until_it_is_raised(v):
    d = v.ok("stage", tower="D", name="Plinth", plan=db.day(30)); i = v.item(d, "Tower D, Plinth"); assert i["amt"] == 0
    db.run("UPDATE stages SET amount=1, flats=1 WHERE id=?", i["id"])      # added before shares existed: the full flat price
    i = v.item(v.ok("amount", stage=i["id"], each=1, flats=1, share=10), "Tower D, Plinth"); assert (i["amt"], i["price"], i["share"]) == (.1, 1, 10)
    assert i["log"][0]["detail"] == "10% of ₹1 cr, 1 flat" or i["log"][-1]["detail"] == "10% of ₹1 cr, 1 flat"
    for bad in ({}, {"each": 1, "flats": 1}, {"each": 1, "share": 5}, {"each": -1, "flats": 1, "share": 5}): assert v.post("amount", stage=i["id"], **bad).status_code == 409
    assert v.post("amount", stage=i["id"], each=1, flats=1, share=10, **{"as": "sales"}).status_code == 409
    db.run("UPDATE stages SET status='raised' WHERE id=?", i["id"]); assert v.post("amount", stage=i["id"], each=2, flats=1, share=10).status_code == 409

def test_samples_are_limited_and_never_use_telegram(app, monkeypatch):
    monkeypatch.setenv("SAMPLES_PER_HOUR", "2")
    from siteyes import web; web.hits.clear()
    monkeypatch.setattr(talk, "send", lambda *a: pytest.fail("a sample must not message anyone"))
    a = Visitor(app); d = a.ok("sample"); a.ok("act", stage=a.item(d, "3rd")["id"], action="ask")
    Visitor(app).ok("sample"); assert Visitor(app).post("sample").status_code == 429

def test_old_samples_are_deleted_but_real_projects_stay(v, ws, sid):
    db.run("UPDATE workspaces SET created_at='2020-01-01'"); flow.drop_old_samples()
    assert [w["id"] for w in db.rows("SELECT id FROM workspaces")] == [ws] and flow.stage(ws, sid)

@pytest.fixture(autouse=True)
def limits():
    from siteyes import web; web.hits.clear()

def test_the_sample_chat_shows_ticks_and_counts_each_reason(v):
    four, pm = v.item(v.first, "4th floor")["id"], {"as": "manager"}
    v.ok("reply", stage=four, text="3 days more", **pm)
    for k in ("material", "labour"): d = v.ok("tap", stage=four, what="c-" + k, **pm)
    assert v.item(d, "4th")["kinds"] == "material,labour" and d["chats"]["manager_step"] == "cause"
    assert {x["kind"]: x["n"] for x in d["me"]["why"]} == {"drawings": 1, "material": 1, "labour": 1}
    d = v.ok("tap", stage=four, what="c-done", **pm); assert d["chats"]["quick"] == {"stage": four, "buttons": [["Change", "change"]]}
    d = v.ok("reply", stage=four, text="steel truck stuck at the plant", **pm); assert "truck" in v.item(d, "4th")["moved"]["words"]

def test_a_stage_can_be_removed_but_not_a_raised_one(v):
    d = v.first; seven, four, raised = (v.item(d, x)["id"] for x in ("7th floor", "4th floor", "Plinth"))
    assert v.post("stage/remove", stage=seven, **{"as": "sales"}).status_code == 409 and v.post("stage/remove", stage=raised).status_code == 409 and v.post("stage/remove", stage=999).status_code == 409
    d = v.ok("stage/remove", stage=seven); assert not [i for i in d["items"] if i["id"] == seven] and not db.rows("SELECT 1 FROM photos WHERE stage_id=?", seven)
    v.ok("reply", stage=four, text="not finished", **{"as": "manager"}); d = v.ok("stage/remove", stage=four)
    assert "ignore Tower E, 4th floor slab" in d["chats"]["manager"][-1]["text"] and not d["chats"].get("quick") and v.post("tap", stage=four, what="fin", **{"as": "manager"}).status_code == 409

def test_the_upload_undo_stays_on_the_page(v):
    assert v.first["me"]["upload"] is None
    v.c.post("/api/upload", data={"sample": "1"}, headers={"X-SiteYes": "1"}); d = v.c.get("/api/state").json
    assert d["me"]["upload"]["added"] == 3 and v.ok("upload/undo")["me"]["upload"] is None

def test_insights_for_the_office_only(v):
    r = v.c.get("/api/insights?days=30").json; assert (r["asked"], r["answered"], r["managers"], r["photos"]) == (4, 3, 1, 8) and r["why"] == [{"kind": "drawings", "n": 1}]
    assert len(r["latest"]) == 7 and r["latest"][0]["m"] == "Tower B, 7th floor slab" and v.c.get("/api/insights?days=junk").json["days"] == 30

def test_a_page_never_runs_an_old_script(tmp_path):
    import hashlib, re
    from pathlib import Path
    from siteyes import web
    c = web.create_app().test_client()
    for page, name in (("/", "site.js"), ("/sample", "app.js")):
        now = hashlib.sha256((Path(web.__file__).parent / "static" / name).read_bytes()).hexdigest()[:10]
        link = re.search(rf"/static/{name}\?v=\w+", c.get(page).text)[0]; assert link.endswith(now) and c.get(link).status_code == 200


def test_every_date_a_stage_had_is_shown_in_order(ws, sid):
    from flask import g
    from siteyes import web
    for n in (5, 9):
        flow.act(ws, sid, "crm", "ask") if flow.stage(ws, sid)["status"] != "manager" else None
        flow.act(ws, sid, "siteyes", "delay", plan=db.day(n), words="labour", kind="labour")
    app = web.create_app()
    with app.test_request_context("/"):
        g.ws, g.role, g.name, g.person = db.row("SELECT * FROM workspaces WHERE id=?", ws), "sales", "S", None
        item = web.state().get_json()["items"][0]
    assert item["moved"]["dates"] == [db.day(1), db.day(5), db.day(9)] and item["needcert"] is True
