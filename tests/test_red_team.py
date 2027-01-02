"""What the red team broke on 2 Jan, so it stays fixed."""
import pytest
from siteyes import calls, db, flow, rules, talk
from test_telegram import PDF, ask, status, tg       # noqa: F401
from test_door import Browser, app, asha       # noqa: F401

def day(y, m, d): return f"{y}-{m:02}-{d:02}"

@pytest.mark.parametrize("text, kind, when", [("2 months late, no labour", "later", day(2027, 3, 2)), ("1 month late because of rain", "later", day(2027, 2, 2)), ("2 mahine lagenge", "later", day(2027, 3, 2)), ("2 महीने लगेंगे", "later", day(2027, 3, 2)),
    ("Slab done by 5 Jan", "later", day(2027, 1, 5)), ("done by 20 Mar", "later", day(2027, 3, 20)), ("done by monday", "later", day(2027, 1, 4)), ("finished on monday", "finished", day(2026, 12, 28)), ("done by yesterday", "finished", day(2027, 1, 1)),
    ("new date 20 March, labour problem", "later", day(2027, 3, 20)), ("2 mahine late, labour nahi hai", "later", day(2027, 3, 2)), ("ho gaya 15 Nov", "finished", day(2026, 11, 15)), ("mon tak", "later", day(2027, 1, 4)),
    ("80% complete", "later", None), ("100% complete", "finished", None), ("aadha ho gaya", "later", None), ("almost done", "later", None), ("casting kal hai", "later", day(2027, 1, 3)), ("slab kal padega", "later", day(2027, 1, 3)), ("kal", "unsure", None),
    ("kal cast hua", "finished", day(2027, 1, 1)), ("haan", "finished", None), ("no", "later", None), ("month end", "later", day(2027, 1, 31)), ("finshed", "finished", None), ("steel kal aayega", "later", None), ("mixer kharab hai", "blocked", None)])
def test_dates(monkeypatch, text, kind, when):
    from datetime import datetime
    monkeypatch.setattr(db, "now", lambda: datetime(2027, 1, 2, 10, 0, tzinfo=db.IST)); k, w = rules.read(text); assert (k, w and w.isoformat()) == (kind, when)

def test_kal_is_asked_about_and_monday_depends_on_the_question(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "kal"); assert "can mean yesterday or tomorrow" in tg.said(1)[-1] and "Tower B, 7th floor slab" in tg.said(1)[-1] and not flow.stage(ws, sid)["done_on"]
    tg.tap(1, f"fin:{sid}"); tg.msg(1, "kal"); assert flow.stage(ws, sid)["done_on"] == db.day(-1) and "finished " in tg.said(1)[-1]

def owner(): return db.row("SELECT id FROM workspaces ORDER BY id DESC LIMIT 1")["id"]
def cert(b, rule): return b.form("/account", what="cert", cert=rule).text

def ready_but_cert(b, monkeypatch):
    ws = owner(); monkeypatch.setattr(talk, "send", lambda *a: 1); pid = flow.add_person(ws, "Dev", "manager", "", "+91 98200 11111"); db.run("UPDATE people SET chat_id=5 WHERE id=?", pid)
    sid = flow.add_stage(ws, "A", "Plinth", db.day(1)); b.api("act", stage=sid, action="ask"); p = db.row("SELECT * FROM people WHERE id=?", pid)
    talk.reply(p, flow.stage(ws, sid), "done today", [(f"f{n}", f"f{n}.jpg") for n in range(4)]); talk.settle(p, sid, "done today"); return ws, sid

def test_a_looser_certificate_rule_frees_waiting_stages(asha, monkeypatch):
    ws, sid = ready_but_cert(asha, monkeypatch); assert status(ws, sid) == "manager"
    assert "1 stage is now ready for demand" in cert(asha, "none") and status(ws, sid) == "crm"

def test_a_stricter_rule_stops_a_demand_without_certificate(asha, monkeypatch):
    ws, sid = ready_but_cert(asha, monkeypatch); cert(asha, "later"); assert status(ws, sid) == "crm"
    cert(asha, "required"); r = asha.api("act", stage=sid, action="raise"); assert r.status_code == 409 and "has not come yet" in r.get_json()["error"] and status(ws, sid) == "crm"
    cert(asha, "later"); assert asha.api("act", stage=sid, action="raise").status_code == 200

def test_sales_cannot_undo_the_crm_teams_note(ws, sid):
    s, _ = calls.log(flow.stage(ws, sid), "Asha", "new date 20 March 2027")
    with pytest.raises(flow.Refused): calls.undo(s, "Priya", "Priya")
    assert calls.undo(s, "Asha", "Asha")["plan"] != "2027-03-20"

def test_removing_a_manager_says_what_still_waits_and_tells_him(asha, monkeypatch):
    ws, sid = ready_but_cert(asha, monkeypatch); told = []; monkeypatch.setattr(talk, "send", lambda p, text, *a: told.append(text) or 1)
    page = asha.c.get("/people").text; assert "1 question still waits for Dev" in page and "Yes, remove Dev" in page and "Change the phone number" in page
    asha.form("/people", what="remove", id=db.row("SELECT id FROM people WHERE name='Dev'")["id"]); assert "no longer the contact for Green Acres" in told[-1]
