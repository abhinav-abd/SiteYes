import json
import pytest, requests
from siteyes import db, events, flow, web
from siteyes.web import create_app
from test_web import Visitor

ORDER = ["workspace_created", "stage_started", "manager_replied", "agent_action", "manager_replied", "agent_action", "demand_ready", "demand_raised"]

@pytest.fixture(autouse=True)
def limits(): web.hits.clear()

def run(app):
    v = Visitor(app); d = v.ok("sample"); nine = v.item(d, "3rd")["id"]
    v.ok("act", stage=nine, action="ask", **{"as": "crm"})
    v.ok("reply", stage=nine, text="ho gaya, kal cast hua, Dev 98765", photos=4, **{"as": "manager"})
    v.ok("tap", stage=nine, what="u-all", **{"as": "manager"})
    v.ok("reply", stage=nine, text="certificate AC-050", cert=True, **{"as": "manager"})
    v.ok("act", stage=nine, action="raise", **{"as": "crm"})
    return v

def test_a_full_sample_run_shows_every_event_in_order():
    run(create_app())
    assert [e["name"] for e in db.rows("SELECT name FROM events ORDER BY id")] == ORDER
    assert all(e["sample"] for e in db.rows("SELECT sample FROM events"))
    assert dict(events.funnel(True))["Reached ready for demand"] == 1 and dict(events.funnel(False))["Signed up"] == 0

def test_posthog_gets_events_without_anything_personal(monkeypatch):
    monkeypatch.setenv("POSTHOG_KEY", "phc_test"); sent = []
    monkeypatch.setattr(events, "post", sent.append)
    run(create_app()); events.line.join()
    assert [e["event"] for e in sent] == ORDER
    text = json.dumps([{k: v for k, v in e.items() if k not in ("timestamp", "distinct_id")} for e in sent])       # their digits can look like an amount
    for private in ("Dev", "98765", "cast hua", "Tower", "AC-050", "1.9"): assert private not in text

def test_analytics_down_does_not_matter(monkeypatch, ws, sid):
    monkeypatch.setenv("POSTHOG_KEY", "phc_test")
    def down(_): raise requests.ConnectionError()
    monkeypatch.setattr(events, "post", down)
    assert flow.act(ws, sid, "crm", "ask")["status"] == "manager"; events.line.join()
    db.run("DROP TABLE events"); events.track(ws, "x")

def test_coming_back_counts_once_on_a_later_day():
    v = Visitor(create_app()); v.ok("sample"); v.c.get("/api/state")
    n = lambda: db.row("SELECT COUNT(*) n FROM events WHERE name='returned'")["n"]
    assert n() == 0
    db.run("UPDATE workspaces SET last_seen='2020-01-01'"); v.c.get("/api/state"); v.c.get("/api/state")
    assert n() == 1

def test_only_safe_details_are_kept(ws):
    events.track(ws, "x", action="ask", note="secret words")
    assert "secret" not in db.row("SELECT props FROM events WHERE name='x'")["props"]
