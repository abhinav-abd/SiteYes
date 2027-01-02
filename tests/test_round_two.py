"""Round two of the red and blue teams, 2 Jan: two project managers on one phone, two sales agents, two projects."""
import pytest
from siteyes import calls, daily, db, flow, insights, talk
from siteyes.web import story
from test_telegram import PDF, ask, status, tg       # noqa: F401
from test_door import Browser, app, asha       # noqa: F401

@pytest.fixture
def john(tg, ws, sid):
    """Dev and John share chat 1. Dev has Tower B, John has Tower A."""
    db.run("UPDATE people SET tower='B' WHERE name='Dev'")
    pid = flow.add_person(ws, "John", "manager", "A"); db.run("UPDATE people SET code='j' WHERE id=?", pid); tg.msg(1, "/start j")
    return flow.add_stage(ws, "A", "2nd floor painting", db.day(1))

def shots(ws, s): return len(flow.photos(flow.stage(ws, s)))
def choices(tg): return [b["text"] for r in tg.out[-1][1]["reply_markup"]["inline_keyboard"] for b in r]

def test_photos_wait_until_he_says_which_stage(tg, ws, sid, john):
    ask(ws, sid); tg.tap(1, f"fin:{sid}"); tg.tap(1, f"d0:{sid}")        # Dev's slab waits for photos
    ask(ws, john); tg.msg(1, "finished today"); assert tg.said(1)[-1] == "Which stage is this about?"
    tg.msg(1, photos=4); assert shots(ws, sid) == shots(ws, john) == 0, "nothing is filed on a guess"
    tg.tap(1, f"pick:{john}"); assert (shots(ws, sid), shots(ws, john)) == (0, 4) and flow.stage(ws, john)["done_on"] == db.day(0)

def test_he_can_type_which_stage(tg, ws, sid, john):
    ask(ws, sid); ask(ws, john); tg.msg(1, "ho gaya aaj"); tg.msg(1, photos=4); tg.msg(1, "tower a"); assert (shots(ws, sid), shots(ws, john)) == (0, 4)
    assert status(ws, sid) == "manager" and not flow.stage(ws, sid)["done_on"]

def test_none_of_these_saves_nothing_and_says_so(tg, ws, sid, john):
    ask(ws, sid); ask(ws, john); tg.msg(1, "2 week delay"); assert choices(tg)[-1] == "None of these"
    tg.tap(1, "none:"); assert "“2 week delay”" in tg.said(1)[-1] and (status(ws, sid), status(ws, john)) == ("manager", "manager")
    tg.tap(1, f"pick:{sid}"); assert "closed" in tg.said(1)[-1] and status(ws, sid) == "manager"

def test_going_on_with_another_question_tells_him_what_was_not_used(tg, ws, sid, john):
    ask(ws, sid); ask(ws, john); tg.msg(1, "finished today"); tg.msg(1, photos=2); tg.tap(1, f"when:{sid}")
    assert any("I did not use “finished today” and 2 photos" in t for t in tg.said(1)) and shots(ws, sid) == shots(ws, john) == 0

def test_photos_when_both_wait_for_photos(tg, ws, sid, john):
    for s in (sid, john): ask(ws, s); tg.tap(1, f"fin:{s}"); tg.tap(1, f"d0:{s}")
    tg.msg(1, photos=4); assert tg.said(1)[-1] == "Which stage is this about?"
    tg.tap(1, f"pick:{sid}"); assert (shots(ws, sid), shots(ws, john)) == (4, 0)

def test_a_reason_typed_after_someone_elses_question(tg, ws, sid, john):
    ask(ws, sid); tg.tap(1, f"when:{sid}"); ask(ws, john); tg.msg(1, "Labour strike"); assert tg.said(1)[-1] == "Which stage is this about?"
    tg.tap(1, f"pick:{sid}"); assert "Labour strike" in flow.stage(ws, sid)["draft"] and status(ws, john) == "manager" and not flow.stage(ws, john)["draft"]

def test_every_message_says_who_it_is_for(tg, ws, sid, john):
    ask(ws, sid); assert tg.said(1)[-1].startswith("For Dev:\nIs Tower B"); ask(ws, john); assert tg.said(1)[-1].startswith("For John:\nIs Tower A")
    db.run("DELETE FROM people WHERE name='John'"); ask(ws, flow.add_stage(ws, "B", "Roof", db.day(1))); assert tg.said(1)[-1].startswith("Is Tower B, Roof")

def test_two_projects_on_one_phone(tg, ws, sid):
    lake = flow.new_workspace("Lake View"); db.run("UPDATE people SET code='l' WHERE id=?", flow.add_person(lake, "Dev", "manager")); tg.msg(1, "/start l")
    other = flow.add_stage(lake, "B", "7th floor slab", db.day(1)); ask(lake, other); ask(ws, sid)
    assert tg.said(1)[-1].startswith("For Green Acres:\nIs Tower B")
    tg.msg(1, "finished today"); assert choices(tg)[:2] == ["Green Acres: Tower B, 7th floor slab", "Lake View: Tower B, 7th floor slab"]
    tg.tap(1, f"pick:{sid}"); assert flow.stage(ws, sid)["done_on"] and not flow.stage(lake, other)["done_on"]
    tg.msg(1, photos=4); assert (shots(ws, sid), shots(lake, other)) == (4, 0)

def test_removing_and_adding_him_again_keeps_his_record(tg, ws, sid, john):
    ask(ws, john); tg.msg(1, "15 din lagega, labour kam hai"); before = insights.report(ws)
    flow.remove_person(db.row("SELECT * FROM people WHERE name='John'")); gone = insights.report(ws)
    assert (gone["in"], gone["answered"]) == (before["in"], before["answered"]) and ("John", "wrote") in [(x["who"], x["action"]) for x in story(flow.stage(ws, john))]
    flow.add_person(ws, "Ravi", "manager", "C"); assert next(p for p in insights.report(ws)["people"] if p["name"] == "Ravi")["in"] == 0, "a new person never gets an old person's answers"
    flow.add_person(ws, "John", "manager", "A"); mine = lambda r: {k: v for k, v in next(p for p in r["people"] if p["name"] == "John").items()}
    assert mine(insights.report(ws)) == mine(before)

def test_history_keeps_the_order_inside_a_minute(tg, ws, sid, john):
    ask(ws, john); s = flow.stage(ws, john); calls.log(s, "Priya", "he said 5 din"); tg.msg(1, "galat hai, maine aisa nahi bola")
    did = [x["action"] for x in story(flow.stage(ws, john))]; assert did.index("call") < did.index("wrote") < did.index("disputed")

def test_a_certificate_is_not_called_0_photos(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "done today", photos=4); tg.msg(1, **PDF); told = [x["detail"] for x in story(flow.stage(ws, sid))]
    assert "Certificate" in told and "0 photos" not in told

def test_undo_of_my_own_note_after_someone_else_called(tg, ws, sid):
    ask(ws, sid); calls.log(flow.stage(ws, sid), "Priya", "5 din"); calls.log(flow.stage(ws, sid), "Rohan", "8 din")
    with pytest.raises(flow.Refused, match="Rohan logged a call after yours"): calls.undo(flow.stage(ws, sid), "Priya", "Priya")

def test_an_old_finish_button_does_not_change_the_date(tg, ws, sid):
    ask(ws, sid); tg.tap(1, f"fin:{sid}"); tg.tap(1, f"d0:{sid}"); tg.tap(1, f"d1:{sid}"); assert flow.stage(ws, sid)["done_on"] == db.day(0) and "already noted" in tg.said(1)[-1]

def test_moving_a_manager_to_another_tower(asha, monkeypatch):
    told = []; monkeypatch.setattr(talk, "send", lambda p, text, *a: told.append(text) or 1); ws = db.row("SELECT id FROM workspaces ORDER BY id DESC LIMIT 1")["id"]
    pid = flow.add_person(ws, "John", "manager", "A", "+91 98200 11111"); db.run("UPDATE people SET chat_id=5 WHERE id=?", pid)
    asha.form("/people", what="tower", id=pid, tower="C"); assert db.row("SELECT tower FROM people WHERE id=?", pid)["tower"] == "C" and "now the contact for Tower C" in told[-1] and "no longer for Tower A" in told[-1]

def test_a_full_name_needs_no_question(tg, ws, sid, john):
    ask(ws, sid); ask(ws, john); tg.tap(1, f"fin:{john}"); tg.msg(1, "Tower B 7th floor slab finished today"); assert flow.stage(ws, sid)["done_on"] and not flow.stage(ws, john)["done_on"]
    tg.msg(1, photos=4); assert (shots(ws, sid), shots(ws, john)) == (4, 0)
    tg.msg(1, "Tower A 2nd floor painting finished today"); tg.msg(1, photos=4); assert (shots(ws, sid), shots(ws, john)) == (4, 4)

def test_photos_held_for_one_stage_never_follow_news_about_another(tg, ws, sid, john):
    ask(ws, sid); ask(ws, john); tg.tap(1, f"fin:{john}"); tg.msg(1, "7th floor finished today"); assert tg.said(1)[-1] == "Which stage is this about?"
    tg.msg(1, photos=4); tg.msg(1, "Tower A painting finished today"); assert (shots(ws, sid), shots(ws, john)) == (0, 0) and any("I did not use “7th floor finished today” and 4 photos" in t for t in tg.said(1)) and flow.stage(ws, john)["done_on"]

def test_an_album_with_a_caption_counts_all_its_photos(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "done today", photos=4); assert [x["detail"] for x in story(flow.stage(ws, sid)) if x["action"] in ("wrote", "sent")] == ["done today", "4 photos"]
