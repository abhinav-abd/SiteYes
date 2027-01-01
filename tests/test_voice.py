"""Voice notes: heard on our own server, said back, and used only after Yes."""
import json, os, subprocess
from datetime import date
import pytest
from siteyes import calls, db, flow, hear, rules, telegram
from test_telegram import alerted, ask, status, tg       # noqa: F401

@pytest.fixture
def voice(tg, monkeypatch):
    monkeypatch.setattr(hear, "ready", lambda: True); monkeypatch.setattr(telegram, "fetch", lambda f: b"ogg")
    def say(text): monkeypatch.setattr(calls, "listen", lambda data: text)
    return say

def test_nothing_changes_until_he_says_yes(tg, ws, sid, voice):
    ask(ws, sid); voice("slab 1 hafte late hoga"); before = flow.stage(ws, sid)
    tg.msg(1, voice={"file_id": "v", "file_size": 9})
    assert tg.said(1)[-1] == "I heard:\nslab 1 hafte late hoga\n\nIs this right?" and flow.stage(ws, sid) == before
    tg.voice(1, yes=False)
    assert flow.stage(ws, sid) == before and "Please type it" in tg.out[-1][1]["text"]
    tg.voice(1); assert flow.stage(ws, sid)["plan"] == db.day(8) and ("You said:\nslab 1 hafte late hoga") in [d.get("text") for m, d in tg.out if m == "editMessageText"]

def test_a_double_tap_counts_once(tg, ws, sid, voice):
    ask(ws, sid); voice("2 din aur lagenge"); tg.voice(1); n = len(tg.out)
    telegram.handle([{"callback_query": tg.last}]); assert len(tg.out) == n + 1, "only the tap is acknowledged"

def test_yes_still_works_after_a_restart(tg, ws, sid, voice):
    ask(ws, sid); voice("kal tak ho jayega"); tg.msg(1, voice={"file_id": "v", "file_size": 9}); text = tg.said(1)[-1]
    telegram.held.clear(); telegram.answered.clear()
    telegram.handle([{"callback_query": {"id": "1", "data": "heard:", "message": {"chat": {"id": 1}, "message_id": 7, "text": text}}}])
    assert flow.stage(ws, sid)["plan"] == db.day(1)

def test_a_message_telegram_no_longer_shows(tg, ws, sid, voice):
    telegram.handle([{"callback_query": {"id": "1", "data": "heard:", "message": {"chat": {"id": 1}, "message_id": 7}}}]); assert "too old" in tg.said(1)[-1]

def test_it_answers_the_message_he_replied_to(tg, ws, sid, voice):
    two = flow.add_stage(ws, "B", "9th floor slab", db.day(1)); ask(ws, sid); ask(ws, two)
    first = db.row("SELECT tg_id FROM messages WHERE stage_id=? AND mine=0", sid)["tg_id"]
    voice("3 din late"); tg.voice(1, reply_to_message={"message_id": first})
    assert status(ws, sid) == "planned" and status(ws, two) == "manager"

def test_two_stages_open_asks_which_after_yes(tg, ws, sid, voice):
    two = flow.add_stage(ws, "B", "9th floor slab", db.day(1)); ask(ws, sid); ask(ws, two); db.run("UPDATE people SET stage_id=NULL")
    voice("3 din late"); tg.voice(1); assert "Which stage" in tg.said(1)[-1]
    tg.tap(1, f"pick:{two}"); assert status(ws, two) == "planned" and status(ws, sid) == "manager"

def test_saying_slash_start_is_only_words(tg, ws, sid, voice):
    ask(ws, sid); voice("/start abc"); tg.voice(1); assert "invite link" not in tg.said(1)[-1]

def test_a_stranger_is_never_listened_to(tg, voice, monkeypatch):
    monkeypatch.setattr(telegram, "heard", lambda m: 1 / 0); tg.msg(99, voice={"file_id": "v"}); assert "invite link" in tg.said(99)[-1]

def test_a_call_note_is_said_back_too(tg, ws, sid, voice):
    alerted(tg, ws, sid); voice("Dev says labour nahi hai, kaam band hai"); tg.voice(5, yes=False); assert status(ws, sid) == "manager"
    tg.voice(5); assert status(ws, sid) == "blocked" and db.row("SELECT voice FROM calls")["voice"] == 1

def test_silence_and_failures_are_explained(monkeypatch):
    monkeypatch.setattr(hear, "ready", lambda: True)
    for out, word in (('{"text": ""}', "could not hear"), ('{"error": "too long"}', "5 minutes"), ('{"error": "InvalidDataError"}', "could not turn"), ("", "could not turn")):
        monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, out.encode()))
        with pytest.raises(flow.Refused, match=word): calls.transcribe(b"x", "voice.ogg")
    def slow(*a, **k): raise subprocess.TimeoutExpired("x", 1)
    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(flow.Refused, match="could not turn"): calls.transcribe(b"x", "voice.ogg")
    assert not calls.one.locked()

def test_the_recording_goes_to_our_own_process_without_keys(monkeypatch):
    monkeypatch.setattr(hear, "ready", lambda: True); monkeypatch.setenv("BOT_TOKEN", "secret"); monkeypatch.setenv("SPEECH_KEY", "k"); seen = []
    monkeypatch.setattr(calls.requests, "post", lambda *a, **k: 1 / 0)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: seen.append(k) or subprocess.CompletedProcess(a, 0, json.dumps({"text": "kal tak"}).encode()))
    assert calls.transcribe(b"x", "voice.oga") == "kal tak" and "BOT_TOKEN" not in seen[0]["env"] and "SPEECH_KEY" not in seen[0]["env"]

@pytest.mark.skipif(not hear.ready(), reason="TinyASR is built in the Dockerfile")
def test_a_broken_recording_does_not_crash(monkeypatch):
    monkeypatch.delenv("TINYASR_DIR")
    with pytest.raises(flow.Refused): calls.transcribe(os.urandom(5000), "voice.ogg")

@pytest.mark.parametrize("text,kind,when", [
    ("10 जनवरी तक काम पूरा हो जाएगा.", "later", (1, 10)), ("१० जनवरी तक हो जाएगा।", "later", (1, 10)), ("We will finish by the 10th of January", "later", (1, 10)), ("finish by 10 of Jan", "later", (1, 10)), ("We will finish by the tenth of January.", "later", (1, 10)), ("twenty-first January tak", "later", (1, 21)), ("fifth floor slab may finish", None, None),
    ("15 जानेवारी पर्यंत काम पूर्ण होईल", "later", (1, 15)), ("पाँचवीं मंज़िल का slab 25 दिसंबर को पूरा हो गया.", "finished", (12, 25)), ("20 तारीख तक हो जाएगा", "later", (1, 20)), ("slab 25 tarikh ko ho gaya", "finished", (12, 25)),
    ("शुक्रवार तक हो जाएगा", "later", (1, 8)), ("दो दिन और लगेंगे", "later", (1, 4)), ("स्लॅब काल पूर्ण झाले", "finished", (1, 1)), ("एक हफ्ते की देरी है, बारिश की वजह से", "later", (1, 9)), ("एक हफ्ते की देवी है बारिश की वजह से", "later", (1, 9)),
    ("2 days", "later", (1, 4)), ("done 2 days ago", "finished", (12, 31)), ("Drawing approve नहीं हुई है, architect का wait कर रहे हैं.", "blocked", None), ("प्लेट आ गई", None, None), ("फ्लैट नंबर 301 और 302 तैयार हैं.", "finished", None)])
def test_dates_as_people_say_them(monkeypatch, text, kind, when):
    monkeypatch.setattr(db, "today", lambda: date(2027, 1, 2))
    got = rules.read(text); assert (got[0], got[1] and (got[1].month, got[1].day)) == (kind, when)

def test_start_and_finish_by_day_of_the_month(monkeypatch):
    monkeypatch.setattr(db, "today", lambda: date(2027, 1, 2)); text = "15 तारीख को काम शुरू होगा और 20 तारीख को खत्म होगा."
    assert rules.restart(text) == "2027-01-15" and rules.read(text) == ("later", date(2027, 1, 20))
    monkeypatch.setattr(db, "today", lambda: date(2027, 1, 30)); assert rules.read("31 tarikh tak")[1] == date(2027, 1, 31)
    monkeypatch.setattr(db, "today", lambda: date(2027, 2, 3)); assert rules.read("31 tarikh tak")[1] == date(2027, 3, 31), "February has no 31st"

def test_hindi_reasons(): assert flow.cause("लेबर कम है, सीमेंट नहीं आया, ड्रॉइंग बाकी") == "material,labour,drawings"
