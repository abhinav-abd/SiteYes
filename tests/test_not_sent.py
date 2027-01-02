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
