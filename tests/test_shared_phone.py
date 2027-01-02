"""The blue team's list, 2 Jan: Sambha (Tower 1) and John (Tower A) on one phone. Each word must land on the right tower."""
import pytest
from siteyes import calls, db, flow, insights, talk, telegram
from test_telegram import PDF, ask, quiet, status, tg       # noqa: F401

@pytest.fixture
def two(tg, ws):
    """A function: two("Plumbing") adds it to both towers and asks both, Sambha first."""
    db.run("UPDATE people SET name='Sambha', tower='1' WHERE name='Dev'")
    db.run("UPDATE people SET code='j' WHERE id=?", flow.add_person(ws, "John", "manager", "A")); tg.msg(1, "/start j")
    def add(name, asked=True, units=()):
        pair = [flow.add_stage(ws, t, name, db.day(1), units=units) for t in ("1", "A")]
        if asked: [ask(ws, s) for s in pair]
        return pair
    return add

def words(s): d = flow.last_delay(s); return d and d["words"]
def wrote(s): return [m["text"] for m in db.rows("SELECT text FROM messages WHERE stage_id=? AND mine=1 ORDER BY id", s)]
def shots(ws, s): return len(flow.photos(flow.stage(ws, s)))
def which(tg): return "Which stage is this about?" in tg.said(1)[-1]

def test_c1_after_one_is_settled_the_others_open_question_counts(tg, ws, two):
    one, a = two("Plumbing"); tg.tap(1, f"when:{one}"); tg.tap(1, f"c-other:{one}"); tg.tap(1, f"when:{a}"); tg.tap(1, f"c-other:{a}"); tg.msg(1, "Labour strike"); tg.msg(1, "7 din"); was = flow.stage(ws, a)["plan"]
    tg.msg(1, "Pipe nahi mila"); assert which(tg) and "Pipe" not in words(a)
    tg.tap(1, f"pick:{one}"); tg.msg(1, "8 din"); assert (flow.stage(ws, one)["plan"], words(one)) == (db.day(8), "Pipe nahi mila") and (flow.stage(ws, a)["plan"], words(a)) == (was, "Labour strike")

@pytest.mark.parametrize("text, tower", [("Tower 1 plumbing pipe nahi mila", 0), ("tower a plumbing crane repair chal raha hai", 1), ("John ka A wing plumbing cement nahi aaya", 1), ("A wing plumbing labour nahi aaya", 1), ("Tower 1 plumbing drawing pending", 0)])
def test_c2_a_named_tower_always_wins(tg, ws, two, text, tower):
    pair = two("Plumbing"); tg.tap(1, f"when:{pair[1 - tower]}"); tg.tap(1, f"c-other:{pair[1 - tower]}")      # the other one is the open conversation
    tg.msg(1, text); assert text in wrote(pair[tower]) and text not in wrote(pair[1 - tower]) and not which(tg)

def test_c2_also_when_the_other_delay_was_just_noted(tg, ws, two):
    one, a = two("Plumbing"); tg.tap(1, f"when:{a}"); tg.tap(1, f"c-labour:{a}"); tg.tap(1, f"c-done:{a}"); tg.tap(1, f"e-2:{a}"); was = flow.stage(ws, a)["plan"]
    tg.msg(1, "Tower 1 plumbing 10 din lagega"); assert flow.stage(ws, one)["plan"] == db.day(10) and flow.stage(ws, a)["plan"] == was

def test_c3_one_question_carries_only_its_own_message(tg, ws, two):
    one, a = two("9th floor slab"); tg.msg(1, "ok"); tg.msg(1, "Tower 1 ka slab ho gaya"); assert wrote(one) == ["Tower 1 ka slab ho gaya"] and not wrote(a)
    tg.msg(1, "A wing 2 din lagega"); assert wrote(a) == ["A wing 2 din lagega"] and flow.stage(ws, a)["plan"] == db.day(2)
    two("Roof"); tg.msg(1, "labour nahi aaya"); tg.msg(1, "ho gaya aaj"); assert which(tg) and any("I did not use “labour nahi aaya”" in t for t in tg.said(1))

def test_c3_an_old_question_runs_out(tg, ws, two, monkeypatch):
    one, a = two("Roof"); tg.msg(1, "finished today"); assert which(tg); t = telegram.time.time(); monkeypatch.setattr(telegram.time, "time", lambda: t + 3600)
    tg.tap(1, f"fin:{a}"); assert any("I did not use “finished today”" in x for x in tg.said(1)) and not wrote(one); tg.tap(1, f"pick:{one}"); assert "closed" in tg.said(1)[-1] and not wrote(one)

def test_c4_proof_follows_its_caption(tg, ws, two):
    one, a = two("Waterproofing"); tg.tap(1, f"fin:{one}"); tg.tap(1, f"d0:{one}"); tg.tap(1, f"fin:{a}"); tg.tap(1, f"d0:{a}")
    tg.msg(1, "Tower 1 waterproofing", photos=4); assert (shots(ws, one), shots(ws, a)) == (4, 0)
    tg.msg(1, photos=4); assert shots(ws, a) == 4 or which(tg)
    tg.msg(1, "Tower 1 waterproofing certificate", **PDF); assert flow.stage(ws, one)["cert_file"] and not flow.stage(ws, a)["cert_file"]

def test_c4_a_certificate_goes_where_one_is_missing(tg, ws, two):
    one, a = two("Waterproofing")
    for s, t in ((one, "Tower 1"), (a, "Tower A")): tg.msg(1, f"{t} waterproofing finished today"); tg.msg(1, photos=4)
    tg.msg(1, **PDF); assert which(tg); tg.tap(1, f"pick:{a}"); assert status(ws, a) == "crm" and not flow.stage(ws, one)["cert_file"]

def done(tg, ws, s, name): tg.msg(1, f"{name} finished today"); tg.msg(1, name, photos=4); tg.msg(1, name, **PDF); assert status(ws, s) == "crm"

def test_c5_taking_back_finished_is_never_lost(tg, ws, two):
    one, a = two("Flooring and tiles"); done(tg, ws, one, "Tower 1 flooring"); done(tg, ws, a, "Tower A flooring"); p1, pa = two("Plumbing"); tg.tap(1, f"when:{p1}")
    tg.msg(1, "galti se bola, kaam khatam nahi hua"); assert which(tg) and not wrote(p1)[1:]
    tg.msg(1, "Tower 1 flooring abhi baaki hai, not finished"); assert (status(ws, one), status(ws, a)) == ("manager", "crm") and "not finished after all" in flow.stage(ws, one)["question"] and "abhi baaki" not in str(wrote(p1))

def test_c6_flats_go_to_the_named_tower(tg, ws, two):
    one, a = two("Kitchen", units=("701", "702", "703", "704")); tg.tap(1, f"fin:{a}"); tg.msg(1, photos=2); tg.msg(1, "Tower 1 kitchen 701 702 ho gaya")
    assert flow.stage(ws, one)["units"] == "701,702" and flow.stage(ws, a)["units"] == "701,702,703,704"

def test_h1_a_correction_after_the_other_manager_answered(tg, ws, two):
    one, a = two("Doors"); tg.msg(1, "Tower 1 doors 9 din lagega, labour kam"); tg.tap(1, f"change:{one}"); tg.tap(1, f"g-finish:{one}"); tg.msg(1, "Tower A doors 5 din lagega, labour kam")
    tg.msg(1, "11 din"); assert which(tg); tg.tap(1, f"pick:{one}"); assert (flow.stage(ws, one)["plan"], flow.stage(ws, a)["plan"]) == (db.day(11), db.day(5))

def test_h2_two_call_notes_and_one_objection(tg, ws, two):
    one, a = two("Painting"); calls.log(flow.stage(ws, one), "Priya", "he said 5 din"); calls.log(flow.stage(ws, a), "Rohan", "he said 6 din")
    tg.msg(1, "nahi, maine aisa nahi bola"); assert which(tg); tg.tap(1, f"pick:{one}"); assert status(ws, one) == "manager" and flow.stage(ws, a)["plan"] == db.day(6)
    calls.log(flow.stage(ws, one), "Priya", "he said 5 din"); ask(ws, two("Roof", False)[1]); tg.msg(1, "Tower A painting wala note galat hai"); assert status(ws, a) == "manager" and flow.stage(ws, one)["plan"] == db.day(5)

def test_h4_a_blocked_stage_is_asked_about_again(tg, ws, sid, monkeypatch):
    monkeypatch.setenv("REMINDER_HOUR", "0"); ask(ws, sid); tg.tap(1, f"why:{sid}"); tg.tap(1, f"c-labour:{sid}"); talk.clock(); assert status(ws, sid) == "blocked"
    db.run("UPDATE delays SET at=?", db.day(-2) + " 00:00"); talk.clock(); assert status(ws, sid) == "manager" and "You told me it is blocked: labour." in tg.said(1)[-1] and "Is Tower B, 7th floor slab finished?" in tg.said(1)[-1]

def test_h5_proof_missing_is_not_no_reply(tg, ws, sid, monkeypatch):
    monkeypatch.setenv("REMINDER_HOUR", "0"); ask(ws, sid); tg.msg(1, "done today", photos=4); quiet(sid, 25); talk.clock(); assert "has not sent the architect" in tg.said(5)[-1] and "No reply" not in tg.said(5)[-1]

def test_every_answer_names_the_stage(tg, ws, two):
    one, a = two("Kitchen", units=("701", "702", "703")); tg.tap(1, f"fin:{one}"); assert "For Sambha:\nTower 1, Kitchen" in tg.said(1)[-1]; tg.msg(1, "701"); assert any("I will ask you about flats" in t and "Tower 1, Kitchen" in t for t in tg.said(1))

def test_a_detail_that_mentions_another_tower_is_not_guessed(tg, ws, two):
    one, a = two("Plumbing"); tg.tap(1, f"when:{one}"); tg.tap(1, f"c-other:{one}"); tg.msg(1, "labour shifted to Tower A"); assert which(tg) and not wrote(a), "unclear, so he is asked"
