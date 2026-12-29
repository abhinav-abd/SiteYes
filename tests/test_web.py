import pytest
from siteyes import db, flow, talk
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
    for path, words in (("/", b"Now ask for the money"), ("/app", b"/static/app.js"), ("/healthz", b"ok"), ("/static/app.js", b"use strict")):
        r = c.get(path); assert r.status_code == 200 and words in r.data
    assert "default-src 'self'" in c.get("/").headers["Content-Security-Policy"]

def test_visitor_takes_a_sample_stage_to_ready_for_demand(v):
    nine = v.item(v.first, "9th floor")["id"]
    v.ok("act", stage=nine, action="ask", **{"as": "crm"})
    d = v.ok("reply", stage=nine, text="ho gaya, kal cast hua", photos=4, **{"as": "engineer"})
    assert v.item(d, "9th")["st"] == "architect" and "Noted" in d["chats"]["engineer"][-1]["text"]
    d = v.ok("reply", stage=nine, text="AC-050", cert=True, **{"as": "architect"})
    d = v.ok("tap", stage=nine, what="yes", **{"as": "vp"})
    assert v.item(d, "9th")["st"] == "crm"
    d = v.ok("act", stage=nine, action="raise", **{"as": "crm"}); assert v.item(d, "9th")["st"] == "raised"
    d = v.ok("act", stage=nine, action="unraise", **{"as": "crm"}); assert v.item(d, "9th")["st"] == "crm"

def test_roles_are_checked_in_the_sample_too(v):
    b = v.item(v.first, "4th floor")["id"]
    v.ok("tap", stage=b, what="yes", **{"as": "architect"})
    assert v.item(v.ok("tap", stage=b, what="yes", **{"as": "engineer"}), "4th")["st"] == "vp"
    assert v.post("act", stage=b, action="approve", **{"as": "crm"}).status_code == 409
    assert v.post("act", stage=b, action="raise", **{"as": "sales"}).status_code == 409

def test_visitors_are_kept_apart(app, v):
    other = Visitor(app); other.ok("sample")
    mine = v.first["items"][0]["id"]
    for path, body in (("act", {"action": "raise"}), ("called", {"called": True}), ("reply", {"text": "x", "as": "engineer"}), ("tap", {"what": "yes", "as": "vp"})):
        assert other.post(path, stage=mine, **body).status_code == 409
    assert mine not in [i["id"] for i in other.c.get("/api/state").json["items"]]
    assert app.test_client().get("/api/state").status_code == 401

def test_other_sites_cannot_post(v):
    assert v.c.post("/api/act", json={"stage": 1, "action": "raise"}).status_code == 403
    assert v.c.post("/api/act", data="x", headers={"X-SiteYes": "1"}).status_code == 403

def test_add_stage_and_its_mistakes(v):
    d = v.ok("stage", tower="Tower D", name="14th floor slab", plan=db.day(30), amount=2.4, flats=24)
    assert v.item(d, "Tower D, 14th")["st"] == "planned"
    for bad in ({"tower": "", "name": "x", "plan": db.day(1)}, {"tower": "D", "name": "14th Floor Slab", "plan": db.day(1)}, {"tower": "E", "name": "x", "plan": "soon"},
                {"tower": "E", "name": "x", "plan": db.day(1), "amount": "lots"}, {"tower": "E", "name": "x", "plan": db.day(1), "flats": -2}):
        assert v.post("stage", **bad).status_code == 409, bad

def test_samples_are_limited_and_never_use_telegram(app, monkeypatch):
    monkeypatch.setenv("SAMPLES_PER_HOUR", "2")
    from siteyes import web; web.hits.clear()
    monkeypatch.setattr(talk, "send", lambda *a: pytest.fail("a sample must not message anyone"))
    a = Visitor(app); d = a.ok("sample"); a.ok("act", stage=a.item(d, "9th")["id"], action="ask")
    Visitor(app).ok("sample"); assert Visitor(app).post("sample").status_code == 429

def test_old_samples_are_deleted_but_real_projects_stay(v, ws, sid):
    db.run("UPDATE workspaces SET created_at='2020-01-01'"); flow.drop_old_samples()
    assert [w["id"] for w in db.rows("SELECT id FROM workspaces")] == [ws] and flow.stage(ws, sid)

@pytest.fixture(autouse=True)
def limits():
    from siteyes import web; web.hits.clear()
