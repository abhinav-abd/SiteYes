import re
import pytest
from siteyes import calls, db, flow, form, mail, talk
from siteyes.flow import act
from siteyes.web import create_app
from conftest import four
from test_door import Browser

class Reply:
    def __init__(self, code): self.status_code = code

class Box(list): code = 200

@pytest.fixture
def box(monkeypatch):
    """A stand-in for Resend: keeps what would have been sent."""
    monkeypatch.setenv("RESEND_KEY", "k"); monkeypatch.setenv("PUBLIC_URL", "https://siteyes.example/")
    b = Box()
    def post(to, subject, text, ref):
        if b.code < 300: b.append({"to": to, "subject": subject, "text": text, "ref": ref, **dict(l.split(": ", 1) for l in text.splitlines() if ": " in l)})
        return Reply(b.code)
    monkeypatch.setattr(mail, "post", post)
    return b

@pytest.fixture
def ready(box, ws, sid):
    db.run("UPDATE workspaces SET crm_email='crm@example.com' WHERE id=?", ws)
    act(ws, sid, "crm", "ask")
    return flow.people(ws, "manager")[0]

def say(pm, ws, sid, text):
    talk.reply(pm, flow.stage(ws, sid), text); talk.settle(flow.people(ws, "manager")[0], sid, text); mail.flush()

def test_a_delay_is_sent_in_the_fixed_layout(box, ready, ws, sid):
    say(ready, ws, sid, "1 week delay, drawings late"); assert not box, "it waits a little for the start date"
    talk.tap(flow.people(ws, "manager")[0], flow.stage(ws, sid), "r-3"); db.run("UPDATE outbox SET due=0"); mail.flush()
    m = box[0]; dmy = lambda n: "-".join(reversed(db.day(n).split("-")))
    assert (m["to"], m["subject"]) == ("crm@example.com", "SITEYES | DELAYED | Tower B | 7th floor slab")
    assert m["Work restarts"] == dmy(3)
    assert (m["Old date"], m["New date"], m["Reason"], m["Message from site"]) == (dmy(1), dmy(8), "Drawings", "1 week delay, drawings late")
    assert (m["Amount due INR"], m["Flats"], m["Link"]) == ("19000000", "18", f"https://siteyes.example/app?stage={sid}")
    mail.flush(); assert len(box) == 1, "each update goes once"

def test_every_update_has_the_same_lines(box, ready, ws, sid):
    say(ready, ws, sid, "steel nahi aaya"); act(ws, sid, "crm", "ask"); four(sid); say(ready, ws, sid, "done today")
    mail.queue(act(ws, sid, "crm", "send_back", why="Photos not clear"), "CORRECTED", note="Sent back"); mail.flush()
    db.run("UPDATE people SET phone='98200 00000' WHERE role='manager'"); talk.nobody(flow.stage(ws, sid), talk.contact(flow.stage(ws, sid))); mail.flush()
    assert [m["Update"] for m in box] == ["BLOCKED", "READY", "CORRECTED", "NO REPLY"]
    assert len({tuple(l.split(":")[0] for l in m["text"].splitlines()) for m in box}) == 1
    assert box[0]["Reason"] == "Material" and box[1]["Certificate no"] == "AC-042" and box[1]["Photos"] == "4" and "98200 00000" in box[3]["Message from site"]

def test_a_delay_waits_a_little_for_its_reason(box, ready, ws, sid):
    say(ready, ws, sid, "3 days more"); assert not box
    talk.tap(flow.people(ws, "manager")[0], flow.stage(ws, sid), "c-labour")
    db.run("UPDATE outbox SET due=0"); mail.flush(); assert box[0]["Reason"] == "Labour"

def test_several_reasons_and_details_reach_the_email(box, ready, ws, sid):
    say(ready, ws, sid, "3 days more"); pm = lambda: flow.people(ws, "manager")[0]
    for k in ("c-labour", "c-material"): talk.tap(pm(), flow.stage(ws, sid), k)
    assert form.typed(pm(), "steel truck is stuck"); db.run("UPDATE outbox SET due=0"); mail.flush()
    assert box[0]["Reason"] == "Material, Labour" and box[0]["Message from site"] == "3 days more / steel truck is stuck"

def test_names_and_messages_cannot_break_the_layout(box, ready, ws):
    odd = flow.add_stage(ws, "C|1", "Plinth | x", db.day(1)); act(ws, odd, "crm", "ask")
    say(ready, ws, odd, "delay 5 days, drawings late\nUpdate: READY | paid"); db.run("UPDATE outbox SET due=0"); mail.flush()
    assert box[0]["subject"].count("|") == 3 and box[0]["text"].count("\nUpdate:") == 0 and box[0]["Update"] == "DELAYED"

def test_undoing_a_call_drops_or_corrects_the_email(box, ready, ws, sid):
    calls.log(flow.stage(ws, sid), "Asha", "drawings late, 5 more days"); calls.undo(flow.stage(ws, sid), "Asha"); mail.flush(); assert not box
    calls.log(flow.stage(ws, sid), "Asha", "drawings late, 5 more days"); mail.flush(); calls.undo(flow.stage(ws, sid), "Asha"); mail.flush()
    assert [m["Update"] for m in box] == ["DELAYED", "CORRECTED"] and box[0]["ref"] in box[1]["Message from site"]

def test_failures_are_tried_again_with_the_same_reference_then_stop(box, ready, ws, sid):
    box.code = 500; say(ready, ws, sid, "1 week delay, drawings late"); db.run("UPDATE outbox SET due=0"); mail.flush()
    o = db.row("SELECT * FROM outbox"); assert o["tries"] == 1 and not o["dead"] and o["due"] > 0
    box.code = 200; db.run("UPDATE outbox SET due=0"); mail.flush(); assert box[0]["ref"] == o["ref"]
    box.code = 403; act(ws, sid, "crm", "ask"); say(ready, ws, sid, "2 day delay, steel late")
    db.run("UPDATE outbox SET due=0 WHERE sent_at IS NULL"); mail.flush()
    assert "address on your Resend account" in db.row("SELECT error FROM outbox WHERE dead=1")["error"]
    box.code = 500; db.run("UPDATE outbox SET dead=0, tries=5, due=0 WHERE sent_at IS NULL"); mail.flush(); assert db.row("SELECT dead FROM outbox WHERE sent_at IS NULL")["dead"]

def test_nothing_is_queued_for_samples_or_without_an_address_or_key(box, ws, sid, monkeypatch):
    s = flow.stage(ws, sid); assert mail.queue(s, "READY") is None
    db.run("UPDATE workspaces SET crm_email='a@b.co', sample=1"); assert mail.queue(s, "READY") is None
    db.run("UPDATE workspaces SET sample=0"); monkeypatch.delenv("RESEND_KEY"); assert mail.queue(s, "READY") is None
    monkeypatch.setenv("RESEND_KEY", "k"); assert mail.queue(s, "READY")
    flow.delete_workspace(ws); assert not db.rows("SELECT 1 FROM outbox")

def test_an_address_gets_updates_only_after_its_code(box):
    app = create_app(); app.config["TESTING"] = True; a = Browser(app); a.signup()
    assert "Check the email" in a.form("/account", what="mail_new", address="nope").text
    a.form("/account", what="mail_new", address="crm@example.com"); code = re.search(r"\d{6}", box[0]["text"])[0]
    email = lambda: db.row("SELECT crm_email FROM workspaces")["crm_email"]
    assert "not right" in a.form("/account", what="mail_code", code="x").text and email() is None
    assert "are on" in a.form("/account", what="mail_code", code=code).text and email() == "crm@example.com"
    a.form("/account", what="mail_test"); assert box[-1]["subject"].startswith("SITEYES | TEST")
    a.form("/account", what="mail_off"); assert email() is None
    box.code = 403; assert "Until a domain is verified" in a.form("/account", what="mail_new", address="other@example.com").text

def test_only_the_crm_team_can_set_it(box):
    app = create_app(); a = Browser(app); a.signup(); db.run("UPDATE people SET role='sales'")
    assert a.form("/account", what="mail_new", address="x@example.com").status_code == 403 and not box
