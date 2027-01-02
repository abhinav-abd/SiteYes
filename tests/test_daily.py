"""Several stages due together: one message a day, then one question at a time."""
import re
from datetime import datetime
import pytest
from siteyes import calls, daily, db, flow, talk, telegram, web
from test_telegram import PDF, tg       # noqa: F401

@pytest.fixture
def at(monkeypatch): return lambda d, h=9: monkeypatch.setattr(db, "now", lambda: datetime(2027, 1, d, h, 0, tzinfo=db.IST))

@pytest.fixture
def six(tg, ws, at):
    at(5); ids = [flow.add_stage(ws, "B", f"{n}th floor slab", "2027-01-10", locked=True) for n in range(4, 10)]
    db.run("UPDATE people SET phone='+91 98200 00000' WHERE role='manager'"); tg.out.clear(); at(7); talk.clock(); return ids

def status(ids): return [db.row("SELECT status FROM stages WHERE id=?", i)["status"] for i in ids]
def press(tg, chat, label):
    """Taps the newest button with this label."""
    for m, d in reversed(tg.out):
        for row in (d.get("reply_markup") or {}).get("inline_keyboard", []) if d.get("chat_id") == chat else []:
            for b in row:
                if b["text"].startswith(label): return tg.tap(chat, b["callback_data"])
    raise AssertionError("no button " + label)

def test_one_message_a_day_not_six(tg, ws, six, at):
    assert len(tg.said(1)) == 1 and tg.said(1)[0].startswith("Hi Dev. 6 stages need an answer") and "Tower B, 9th floor slab" in tg.said(1)[0] and status(six) == ["manager"] * 6
    talk.clock(); assert len(tg.said(1)) == 1
    at(8); talk.clock(); talk.clock()
    assert len(tg.said(1)) == 2 and tg.said(1)[1].startswith("Reminder: 6 stages still")
    calls_ = [t for t in tg.said(5) if "No reply" in t]; assert len(calls_) == 1 and "about 6 stages" in calls_[0] and "+91 98200 00000" in calls_[0]
    assert all(db.row("SELECT alerted FROM stages WHERE id=?", i)["alerted"] for i in six), "the website shows every one"
    assert len(db.rows("SELECT 1 FROM history WHERE action='reminded'")) == 6

def test_start_asks_one_at_a_time_and_goes_on_by_itself(tg, ws, six):
    press(tg, 1, "Start"); assert tg.said(1)[-1].startswith("1 of 6\nIs Tower B, 4th floor slab finished?") and len(tg.said(1)) == 2
    # late, with a reason in the same message
    tg.msg(1, "labour kam hai, 15 tak ho jayega"); assert flow.stage(ws, six[0])["plan"] == "2027-01-15" and tg.said(1)[-1].startswith("2 of 6\nIs Tower B, 5th")
    assert "To add details" not in " ".join(tg.said(1)), "what he types next is about the next stage"
    # late without a reason: it stays on this stage until he has given one
    tg.msg(1, "3 din aur lagenge"); assert "reason" in tg.said(1)[-1] and "2 of 6" not in tg.said(1)[-1]
    press(tg, 1, "Labour"); press(tg, 1, "Done"); assert tg.said(1)[-1].startswith("3 of 6\nIs Tower B, 6th") and flow.last_delay(six[1])["kind"] == "labour"
    # finished, with the proof
    tg.msg(1, "ho gaya, kal cast hua", photos=4); assert "certificate" in tg.said(1)[-1]
    tg.msg(1, "AC-9", **PDF); assert status(six)[2] == "crm" and tg.said(1)[-1].startswith("4 of 6")
    # not now
    press(tg, 1, "Later"); assert tg.said(1)[-1].startswith("5 of 6") and status(six)[3] == "manager"
    # blocked
    press(tg, 1, "Blocked"); press(tg, 1, "Material"); assert "5 of 6" in "".join(tg.said(1)[-3:]); press(tg, 1, "Done"); press(tg, 1, "Not sure"); assert status(six)[4] == "blocked" and tg.said(1)[-1].startswith("6 of 6\nIs Tower B, 9th")
    tg.msg(1, "16 tak, drawings late"); assert tg.said(1)[-1].startswith("That is all for now. Thank you. 1 stage still needs") and not daily.run(talk.contact(flow.stage(ws, six[0])))
    assert status(six) == ["planned", "planned", "crm", "manager", "blocked", "planned"]

def test_every_answer_goes_to_the_stage_that_was_asked(tg, ws, six):
    press(tg, 1, "Start")
    for n in range(6): tg.msg(1, f"labour short, {12 + n} tak ho jayega")
    assert [flow.stage(ws, i)["plan"] for i in six] == [f"2027-01-{12 + n}" for n in range(6)] and tg.said(1)[-1] == "That is all for now. Thank you."

def test_half_finished_proof_can_wait(tg, ws, six):
    press(tg, 1, "Start"); tg.msg(1, "ho gaya kal"); assert "photos" in tg.said(1)[-1]
    press(tg, 1, "Later"); assert tg.said(1)[-1].startswith("2 of 6") and flow.stage(ws, six[0])["done_on"] == "2027-01-06"

def test_later_counts_as_an_answer_today_and_he_is_asked_tomorrow(tg, ws, six, at):
    at(8, 8); press(tg, 1, "Start")
    for _ in range(6): press(tg, 1, "Later")
    n = len(tg.said(1)); at(8, 9); talk.clock(); assert len(tg.said(1)) == n and not any("No reply" in t for t in tg.said(5))
    at(9); talk.clock(); assert tg.said(1)[-1].startswith("Reminder: 6 stages") and not any("No reply" in t for t in tg.said(5))
    at(10); talk.clock(); assert len([t for t in tg.said(5) if "No reply" in t]) == 1, "still nothing a day after that reminder"

def test_answering_a_quoted_or_older_stage_keeps_the_place(tg, ws, six):
    press(tg, 1, "Start"); first = db.row("SELECT tg_id FROM messages WHERE stage_id=? ORDER BY id DESC LIMIT 1", six[0])["tg_id"]
    press(tg, 1, "Later"); assert tg.said(1)[-1].startswith("2 of 6")
    tg.msg(1, "labour short, 20 tak ho jayega", reply_to_message={"message_id": first})
    assert flow.stage(ws, six[0])["plan"] == "2027-01-20" and flow.stage(ws, six[1])["status"] == "manager" and daily.run(talk.contact(flow.stage(ws, six[1])))["ids"][0] == six[1]

def test_a_voice_note_moves_on_too(tg, ws, six, monkeypatch):
    monkeypatch.setattr(calls, "can_hear", lambda: True); monkeypatch.setattr(telegram, "fetch", lambda f: b"x"); monkeypatch.setattr(calls, "transcribe", lambda d, n: "labour kam hai, 15 tak ho jayega")
    press(tg, 1, "Start"); tg.voice(1); assert flow.stage(ws, six[0])["plan"] == "2027-01-15" and tg.said(1)[-1].startswith("2 of 6")

def test_one_stage_is_asked_as_before(tg, ws, at):
    at(5); flow.add_stage(ws, "B", "Plinth", "2027-01-10", locked=True); tg.out.clear(); at(7); talk.clock()
    assert tg.said(1) == ["Is Tower B, Plinth finished?\nPlease reply by 8 Jan."] and "Later" not in str(tg.out)

def test_each_manager_gets_only_his_own(tg, ws, at):
    at(5); flow.add_person(ws, "Ravi", "manager", "C"); db.run("UPDATE people SET chat_id=2, tower='B' WHERE name='Dev'"); db.run("UPDATE people SET chat_id=3 WHERE name='Ravi'")
    for t in "BC":
        for n in (1, 2): flow.add_stage(ws, t, f"Level {n}", "2027-01-10", locked=True)
    tg.out.clear(); at(7); talk.clock(); assert len(tg.said(2)) == len(tg.said(3)) == 1 and "Tower C" not in tg.said(2)[0] and "Tower B" not in tg.said(3)[0]
    pid = db.row("SELECT id FROM people WHERE name='Dev'")["id"]; tg.tap(3, f"go:{pid}"); assert "not open for you" in tg.said(3)[-1]
    at(8); talk.clock(); assert len([t for t in tg.said(5) if "No reply" in t]) == 2

def test_start_again_or_too_late(tg, ws, six):
    press(tg, 1, "Start"); press(tg, 1, "Later"); start = next(b for m, d in tg.out for r in (d.get("reply_markup") or {}).get("inline_keyboard", []) for b in r if b["text"] == "Start")["callback_data"]
    tg.tap(1, start); assert tg.said(1)[-1].startswith("1 of 6")
    db.run("UPDATE stages SET status='raised'"); tg.tap(1, start); assert "Nothing is waiting" in tg.said(1)[-1]

def test_a_stage_that_moved_on_meanwhile_is_skipped(tg, ws, six):
    press(tg, 1, "Start"); db.run("UPDATE stages SET status='planned' WHERE id=?", six[1]); tg.msg(1, "labour short, 15 tak ho jayega"); assert "6th floor" in tg.said(1)[-1]

def test_one_call_note_covers_all_of_them_from_telegram(tg, ws, six, at):
    at(8); talk.clock(); n = len(tg.said(1)); tg.msg(5, "Spoke to Dev. Labour short, all slabs will finish by 20 Jan")
    press(tg, 5, "All 6 stages with Dev")
    assert {flow.stage(ws, i)["plan"] for i in six} == {"2027-01-20"} and len(db.rows("SELECT 1 FROM calls")) == 6 and "Logged the call about 6 stages" in tg.said(5)[-1]
    assert len(tg.said(1)) == n + 1 and "6 stages" in tg.said(1)[-1], "one message to him, not six"

def test_one_call_note_for_a_single_stage_still_works(tg, ws, six, at):
    at(8); talk.clock(); tg.msg(5, "Labour short, will finish by 20 Jan"); press(tg, 5, "Tower B, 5th"); assert [flow.stage(ws, i)["plan"] for i in six].count("2027-01-20") == 1

def test_joining_with_several_waiting_sends_one_message(tg, ws, six):
    db.run("UPDATE people SET chat_id=NULL, code='again' WHERE role='manager'"); tg.out.clear(); tg.msg(9, "/start again")
    assert len(tg.said(9)) == 2 and "6 stages need an answer" in tg.said(9)[1]

def test_if_telegram_is_down_every_stage_says_so(tg, ws, at, monkeypatch):
    at(5); ids = [flow.add_stage(ws, "B", f"Level {n}", "2027-01-10", locked=True) for n in (1, 2)]; monkeypatch.setattr(talk, "send", lambda *a: None); at(7); talk.clock()
    assert all("Not delivered" in flow.stage(ws, i)["question"] for i in ids)
