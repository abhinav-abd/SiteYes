"""What the blue team, playing the project manager, could not get across on 2 Jan."""
import pytest
from datetime import datetime
from siteyes import calls, db, flow, rules, talk
from test_telegram import PDF, ask, status, tg       # noqa: F401

NAME = "Tower B, 7th floor slab"
def finish(tg, ws, sid): ask(ws, sid); tg.msg(1, "ho gaya today", photos=4); tg.msg(1, "AC-1", **PDF); assert status(ws, sid) == "crm"

@pytest.mark.parametrize("text, kind", [("almost done, 2 din aur", "later"), ("shuttering ho gaya, slab kal", "unsure"), ("finish karna hai abhi", "later"), ("done?", None), ("cement khatam ho gaya", "blocked"), ("dono ho gaye", "finished"), ("baaki kal bhejta hu", None), ("ho gaya sir, photo bhejta hu", "finished"), ("90%", "later")])
def test_replies(monkeypatch, text, kind):
    monkeypatch.setattr(db, "now", lambda: datetime(2027, 1, 2, 10, 0, tzinfo=db.IST)); assert rules.read(text)[0] == kind

@pytest.mark.parametrize("text", ["ruko, slab abhi pura nahi hua, galti se bheja", "slab not finished, please correct", "Not finished"])
def test_he_can_take_back_finished(tg, ws, sid, text):
    finish(tg, ws, sid); tg.msg(1, text); assert status(ws, sid) == "manager"
    assert any("do not raise the demand" in t and text in t for t in tg.said(5)) and text in flow.stage(ws, sid)["question"] and "What is the reason" in tg.said(1)[-1]
    with pytest.raises(flow.Refused): flow.act(ws, sid, "crm", "raise")

def test_after_the_demand_is_raised_the_crm_team_is_told(tg, ws, sid):
    finish(tg, ws, sid); flow.act(ws, sid, "crm", "raise"); tg.msg(1, "galat bol diya, slab baki hai")
    assert status(ws, sid) == "raised" and "already raised" in tg.said(1)[-1] and "call and check" in tg.said(5)[-1] and "slab baki hai" in flow.stage(ws, sid)["question"]

def test_a_delay_after_finished_is_checked_first(tg, ws, sid):
    finish(tg, ws, sid); tg.msg(1, "1 week delay"); assert "not finished after all?" in tg.said(1)[-1] and status(ws, sid) == "crm"
    tg.tap(1, f"drop:{sid}"); assert "stays finished" in tg.said(1)[-1] and status(ws, sid) == "crm"
    tg.msg(1, "1 week delay"); tg.tap(1, f"pick:{sid}"); assert status(ws, sid) == "planned" and flow.stage(ws, sid)["plan"] > db.day(5)

def test_chat_after_finished_changes_nothing(tg, ws, sid):
    finish(tg, ws, sid)
    for t in ("one more thing", "thank you sir", "ok", "photo kal bhejta hu"): tg.msg(1, t); assert status(ws, sid) == "crm", t

def test_he_can_dispute_a_call_note(tg, ws, sid):
    ask(ws, sid); was = flow.stage(ws, sid)["plan"]; calls.log(flow.stage(ws, sid), "Asha", "delay 3 weeks, material"); assert status(ws, sid) == "planned" and "reply here" in tg.said(1)[-1]
    tg.msg(1, "ye galat hai"); s = flow.stage(ws, sid); assert (s["status"], s["plan"]) == ("manager", was) and "ye galat hai" in s["question"] and "ye galat hai" in tg.said(5)[-1] and "told the CRM team" in tg.said(1)[-1]
    calls.log(s, "Asha", "delay 3 weeks, material"); tg.msg(1, "maine aisa nahi bola, kal ho jayega"); assert flow.stage(ws, sid)["plan"] == db.day(1)

def test_every_message_gets_an_answer_while_a_stage_is_chosen(tg, ws, sid):
    two = flow.add_stage(ws, "C", "Plinth", db.day(1)); ask(ws, sid); ask(ws, two); tg.msg(1, "ho gaya"); n = len(tg.said(1)); tg.msg(1, "hello"); assert len(tg.said(1)) == n + 1
    tg.msg(1, "Tower C ka 10 din lagega"); assert status(ws, two) == "planned" and status(ws, sid) == "manager"

def test_not_yet_clears_finished_at_once(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "done today"); assert flow.stage(ws, sid)["done_on"]; tg.msg(1, "galti se bola, slab nahi hua"); assert not flow.stage(ws, sid)["done_on"]
    tg.msg(1, "Labour"); tg.tap(1, f"fin:{sid}"); 

def test_a_tower_that_is_not_his(tg, ws, sid):
    ask(ws, sid); was = flow.stage(ws, sid)["plan"]; tg.msg(1, "Tower D 20 Jan tak"); assert flow.stage(ws, sid)["plan"] == was and "Which stage" in tg.said(1)[-1]

def test_a_date_that_has_passed_is_not_next_year(tg, ws, sid, monkeypatch):
    monkeypatch.setattr(db, "now", lambda: datetime(2027, 1, 2, 10, 0, tzinfo=db.IST)); ask(ws, sid); tg.tap(1, f"when:{sid}"); tg.tap(1, f"c-labour:{sid}"); tg.tap(1, f"c-done:{sid}"); tg.msg(1, "30 Dec"); assert "30 Dec is already over" in tg.said(1)[-1] and status(ws, sid) == "manager"

def test_unclear_photos_ask_only_for_photos(tg, ws, sid):
    finish(tg, ws, sid); talk.announce(flow.act(ws, sid, "crm", "send_back", why="photo dhundhla hai")); assert "send 4 photos" in tg.said(1)[-1]
    tg.msg(1, photos=4); assert status(ws, sid) == "crm"

def test_extra_photos_get_one_answer(tg, ws, sid):
    finish(tg, ws, sid); n = len(tg.said(1)); tg.msg(1, photos=4); assert len(tg.said(1)) == n + 1 and "already have the photos" in tg.said(1)[-1]

def test_he_names_the_finished_floor_while_talking_about_another(tg, ws, sid):
    finish(tg, ws, sid); two = flow.add_stage(ws, "B", "8th floor slab", db.day(1)); ask(ws, two); tg.msg(1, "8th floor 2 din aur, labour"); assert status(ws, two) == "planned"
    tg.msg(1, "ruko, 7th floor abhi pura nahi hua, galti se bheja"); assert status(ws, sid) == "manager" and flow.stage(ws, two)["plan"] == db.day(2)

def test_a_question_open_on_another_stage_is_still_answered(tg, ws, sid):
    finish(tg, ws, sid); two = flow.add_stage(ws, "B", "8th floor slab", db.day(1)); ask(ws, two); tg.msg(1, "nahi hua, 3 din aur"); assert status(ws, sid) == "crm" and status(ws, two) != "crm" and "reason" in tg.said(1)[-1]

def test_the_history_holds_his_own_words(tg, ws, sid):
    from siteyes.web import story
    finish(tg, ws, sid); lines = [(x["who"], x["action"], x["detail"]) for x in story(flow.stage(ws, sid))]; assert ("Dev", "wrote", "ho gaya today") in lines and ("Dev", "sent", "3 photos") in lines and ("Dev", "wrote", "AC-1") in lines
