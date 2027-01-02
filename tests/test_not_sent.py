"""A question that could not be sent says so, with the reason as it is now. From a real project on 2 Jan."""
from siteyes import daily, db, flow, talk
from test_telegram import ask, tg       # noqa: F401
from test_door import app, asha       # noqa: F401

def first(b): return b.c.get("/api/state").get_json()["items"][0]

def test_the_reason_follows_what_is_true_now(asha, monkeypatch):
    ws = db.row("SELECT id FROM workspaces ORDER BY id DESC LIMIT 1")["id"]
    sid = flow.add_stage(ws, "A", "Flooring and tiles", db.day(1)); asha.api("act", stage=sid, action="ask")
    i = first(asha); assert (i["st"], i["unsent"], i["q"]) == ("manager", "none", None)
    pid = flow.add_person(ws, "John", "manager", "A", "+91 98200 11111"); i = first(asha); assert (i["unsent"], i["pm"]) == ("join", "John"), "John is here now, so it must not say nobody is added"
    db.run("UPDATE people SET chat_id=77 WHERE id=?", pid); assert first(asha)["unsent"] == "retry"
    monkeypatch.setattr(talk, "send", lambda *a: 1); asha.api("act", stage=sid, action="resend"); assert first(asha)["unsent"] is None and first(asha)["due"] == db.day(1)

def test_he_is_asked_as_soon_as_he_joins_and_his_day_starts_then(tg, ws, sid):
    db.run("UPDATE people SET chat_id=NULL, code='new' WHERE role='manager'"); ask(ws, sid); assert talk.unsent(flow.stage(ws, sid), talk.contact(flow.stage(ws, sid))) == "join"
    db.run("UPDATE stages SET quiet_since='2020-01-01 09:00', due='2020-01-02', alerted='2020-01-02 09:00' WHERE id=?", sid)
    tg.msg(8, "/start new"); s = flow.stage(ws, sid)
    assert "Is Tower B, 7th floor slab finished?" in tg.said(8)[-1] and "today" not in tg.said(8)[-1] and s["question"] is None and s["alerted"] is None and s["due"] == db.day(1) and s["quiet_since"][:10] == db.day(0)

def test_the_crm_team_is_not_told_he_ignored_a_question_he_never_got(tg, ws, sid):
    db.run("UPDATE people SET chat_id=NULL WHERE role='manager'"); s = flow.stage(ws, sid); p = talk.contact(s); daily.nobody(p, [s])
    assert "Dev has not joined Telegram yet" in tg.said(5)[-1] and "No reply from" not in tg.said(5)[-1]

def test_a_new_manager_is_not_shown_as_asked(asha, monkeypatch):
    ws = db.row("SELECT id FROM workspaces ORDER BY id DESC LIMIT 1")["id"]; sent = []
    monkeypatch.setattr(talk, "send", lambda p, *a: sent.append(p["name"]) or 1)
    dev, abu = flow.add_person(ws, "Dev", "manager", "A"), flow.add_person(ws, "Abu", "manager"); db.run("UPDATE people SET chat_id=id WHERE role='manager'")
    sid = flow.add_stage(ws, "A", "Plinth", db.day(1)); asha.api("act", stage=sid, action="ask"); assert sent == ["Dev"] and first(asha)["unsent"] is None
    db.run("DELETE FROM people WHERE id=?", dev); i = first(asha); assert (i["pm"], i["unsent"]) == ("Abu", "new")
    asha.api("act", stage=sid, action="resend"); assert sent == ["Dev", "Abu"] and first(asha)["unsent"] is None
    db.run("DELETE FROM people WHERE id=?", abu); assert first(asha)["unsent"] == "none"

def test_a_tower_without_a_manager_is_the_next_step(asha):
    ws = db.row("SELECT id FROM workspaces ORDER BY id DESC LIMIT 1")["id"]; flow.add_person(ws, "Dev", "manager", "A", "+91 98200 11111"); flow.add_stage(ws, "B", "Plinth", db.day(30))
    assert asha.c.get("/api/state").get_json()["me"]["todo"][0] == ["Add Tower B’s project manager", "/people#add"]

def test_insights_count_only_what_reached_him(asha, monkeypatch):
    ws = db.row("SELECT id FROM workspaces ORDER BY id DESC LIMIT 1")["id"]; pid = flow.add_person(ws, "Dev", "manager"); sid = flow.add_stage(ws, "A", "Plinth", db.day(1))
    asha.api("act", stage=sid, action="ask"); x = asha.c.get("/api/insights").get_json(); assert (x["asked"], x["out"], x["contacted"]) == (0, 0, 0)
    db.run("UPDATE people SET chat_id=5 WHERE id=?", pid); monkeypatch.setattr(talk, "send", lambda *a: 1); asha.api("act", stage=sid, action="resend")
    x = asha.c.get("/api/insights").get_json(); assert (x["asked"], x["out"], x["contacted"]) == (1, 1, 1)

def test_a_call_note_does_not_promise_to_wait_for_someone_not_asked(tg, ws, sid):
    ask(ws, sid); db.run("UPDATE stages SET alerted='2026-01-01 09:00'"); tg.msg(5, "He will check and tell"); assert "wait for a reply until" in tg.said(5)[-1]
    db.run("UPDATE people SET chat_id=NULL WHERE role='manager'"); db.run("UPDATE stages SET alerted='2026-01-01 09:00'"); tg.msg(5, "He will check and tell"); assert "Logged the call" in tg.said(5)[-1] and "wait for a reply" not in tg.said(5)[-1]

def test_a_name_or_tower_with_code_in_it_is_only_text(asha):
    ws = db.row("SELECT id FROM workspaces ORDER BY id DESC LIMIT 1")["id"]; flow.add_person(ws, "Dev", "manager", "<b>x</b>", "+91 98200 11111")
    assert "<b>x</b>" not in asha.c.get("/people").text
