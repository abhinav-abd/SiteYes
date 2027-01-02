"""The whole flow over a fake Telegram."""
from datetime import timedelta
import pytest
from siteyes import calls, daily, db, flow, talk, telegram

@pytest.fixture
def tg(ws, monkeypatch):
    class T:
        out, n = [], 100
        chats = {}
        def api(self, method, files=None, **d):
            T.n += 1
            self.out.append((method, d))
            return {"message_id": T.n, "file_path": "x"}
        def join(self, role, chat):
            p = flow.people(ws, role)[0]
            telegram.handle([{"message": {"chat": {"id": chat, "type": "private"}, "text": "/start " + p["code"]}}])
        def msg(self, chat, text="", photos=0, **k):
            base = {"chat": {"id": chat, "type": "private"}}
            many = [{"message": {**base, "photo": [{"file_id": f"ph{i}"}], **({"caption": text} if i == 0 and text else {}), **k}} for i in range(photos)]
            telegram.handle(many or [{"message": {**base, **({"text": text} if text and "document" not in k else {"caption": text}), **k}}])
        def tap(self, chat, data): telegram.handle([{"callback_query": {"id": "1", "data": data, "message": {"chat": {"id": chat}}}}])
        def voice(self, chat, yes=True, **k):
            """A voice note, and his answer to "Is this right?"."""
            self.msg(chat, voice={"file_id": "v", "file_size": 9}, **k)
            d = self.out[-1][1]; button = d["reply_markup"]["inline_keyboard"][0][0 if yes else 1]["callback_data"]
            self.last = {"id": "1", "data": button, "message": {"chat": {"id": chat}, "message_id": T.n, "text": d["text"]}}
            telegram.handle([{"callback_query": self.last}])
        def said(self, chat): return [d["text"] for m, d in self.out if m == "sendMessage" and d["chat_id"] == chat]
    t = T(); t.out = []
    telegram.held.clear(); telegram.answered.clear()
    monkeypatch.setattr(telegram, "api", t.api)
    monkeypatch.setattr(telegram, "save", lambda f, ext="jpg": f"{f}.{ext}")
    monkeypatch.setattr(talk, "send", telegram.send)
    t.join("manager", 1)
    db.run("UPDATE people SET tgcode='crmcode' WHERE role='crm'")
    telegram.handle([{"message": {"chat": {"id": 5, "type": "private"}, "text": "/start crmcode"}}])
    return t

PDF = {"document": {"file_id": "cert1", "mime_type": "application/pdf"}}

def ask(ws, sid): talk.announce(flow.act(ws, sid, "crm", "ask"))
def status(ws, sid): return flow.stage(ws, sid)["status"]

def quiet(sid, hours):
    db.run("UPDATE stages SET quiet_since=? WHERE id=?", (db.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M"), sid)

def test_photos_and_certificate_to_ready_for_demand(tg, ws, sid):
    ask(ws, sid)
    assert "Is Tower B, 7th floor slab finished?" in tg.said(1)[-1]
    tg.msg(1, "ho gaya, kal cast hua", photos=4)
    assert status(ws, sid) == "manager" and "certificate" in tg.said(1)[-1]
    tg.msg(1, "AC-042", **PDF)
    s = flow.stage(ws, sid)
    assert (s["status"], s["finished"], s["cert_no"], s["cert_file"]) == ("crm", db.day(-1), "AC-042", "doc:cert1:cert1.pdf")
    assert "ready for demand" in tg.said(5)[-1]
    tg.msg(1, "one more thing"); assert status(ws, sid) == "crm"

def test_certificate_first_and_as_a_photo(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "certificate", photos=1)
    assert flow.stage(ws, sid)["cert_file"].startswith("photo:") and len(flow.photos(flow.stage(ws, sid))) == 0
    tg.msg(1, "done today", photos=4); assert status(ws, sid) == "crm"

def test_a_site_photo_sent_as_a_file_is_not_taken_as_the_certificate(tg, ws, sid):
    ask(ws, sid); tg.msg(1, document={"file_id": "p9", "mime_type": "image/jpeg"})
    s = flow.stage(ws, sid); assert not s["cert_file"] and len(flow.photos(s)) == 1
    tg.msg(1, document={"file_id": "z", "mime_type": "application/zip"}); assert "PDF" in tg.said(1)[-1]

def test_one_thing_is_asked_at_a_time(tg, ws, sid):
    ask(ws, sid); assert len(tg.said(1)[-1].splitlines()) == 2, "the first message is short"
    tg.tap(1, f"fin:{sid}"); assert "When did the work finish" in tg.said(1)[-1]
    tg.tap(1, f"d1:{sid}"); assert "send 4 photos" in tg.said(1)[-1]
    tg.msg(1, photos=3); assert "3 of 4" in tg.said(1)[-1]
    tg.msg(1, photos=1); assert "certificate" in tg.said(1)[-1] and status(ws, sid) == "manager"
    db.run("UPDATE messages SET at='2020-01-01 10:00'")
    tg.msg(1, photos=1)         # no caption needed, because the certificate was just asked for
    s = flow.stage(ws, sid); assert (s["status"], s["finished"]) == ("crm", db.day(-1)) and s["cert_file"].startswith("photo:")

def test_a_late_album_photo_is_not_taken_as_the_certificate(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "done today", photos=4); tg.msg(1, photos=1, media_group_id="9")
    s = flow.stage(ws, sid); assert not s["cert_file"] and len(flow.photos(s)) == 5

def test_the_reminder_asks_only_for_what_is_left(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "done today", photos=4); talk.announce(flow.stage(ws, sid), "Reminder:")
    assert "finished?" not in tg.said(1)[-1] and "certificate" in tg.said(1)[-1]

def test_the_reason_for_a_delay_is_asked_and_counted(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "3 days more"); assert "What is the reason" in tg.said(1)[-1] and not flow.last_delay(sid)["words"]
    tg.tap(1, f"c-drawings:{sid}"); assert flow.last_delay(sid)["kind"] == "drawings"
    ask(ws, sid); tg.msg(1, "2 days more"); tg.msg(1, "steel not delivered by vendor")
    d = flow.last_delay(sid); assert (d["kind"], d["words"], status(ws, sid)) == ("material", "steel not delivered by vendor", "planned")
    ask(ws, sid); tg.msg(1, "1 week delay, labour nahi hai"); assert flow.last_delay(sid)["kind"] == "labour" and "reason" not in tg.said(1)[-1]
    ask(ws, sid); tg.tap(1, f"why:{sid}"); tg.tap(1, f"c-material:{sid}"); assert flow.stage(ws, sid)["blocked"] == "Material"

def test_he_can_tick_several_reasons_and_add_details(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "3 days more")
    for what in ("material", "labour", "other", "other"): tg.tap(1, f"c-{what}:{sid}")
    assert flow.last_delay(sid)["kind"] == "material,labour", "a second tap takes the tick off"
    marks = [d for m, d in tg.out if m == "editMessageReplyMarkup"]
    assert [b["text"] for row in marks[-1]["reply_markup"]["inline_keyboard"] for b in row] == ["✓ Material", "✓ Labour", "Drawings", "Other", "Done"]
    tg.tap(1, f"c-done:{sid}"); assert "Reason: material, labour" in tg.said(1)[-1] and "Material, Labour" in tg.said(5)[-1]
    post = "Steel truck stuck at the plant since Friday. Vendor says it comes on 3 Jan. Only 6 of 14 workers came this week."
    tg.msg(1, post); tg.msg(1, "consultant also changed two drawings")
    d = flow.last_delay(sid); assert d["kind"] == "material,labour,drawings" and post in d["words"] and "consultant" in d["words"]
    assert flow.stage(ws, sid)["plan"] == db.day(3), "a date inside the details does not move the plan"
    assert "Vendor says" in " ".join(tg.said(5)) and "Added" in tg.said(1)[-1]

def test_done_without_a_tick_asks_again(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "3 days more"); tg.tap(1, f"c-done:{sid}"); assert "at least one" in tg.said(1)[-1]

def test_blocked_takes_several_reasons_and_details(tg, ws, sid):
    ask(ws, sid); tg.tap(1, f"why:{sid}"); tg.tap(1, f"c-material:{sid}"); tg.tap(1, f"c-labour:{sid}")
    assert flow.stage(ws, sid)["blocked"] == "Material, Labour"
    tg.msg(1, "cement supplier stopped credit"); assert flow.stage(ws, sid)["blocked"] == "Material, Labour. cement supplier stopped credit"
    assert len(db.rows("SELECT 1 FROM delays")) == 1

def test_other_news_after_the_reason_is_not_taken_as_a_detail(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "3 days more, labour short"); tg.msg(1, "slab will be ready by " + db.nice(db.day(9)) + ", labour is back")
    assert flow.stage(ws, sid)["plan"] == db.day(9)
    tg.msg(1, "slab cast done today"); assert "4 photos" in tg.said(1)[-1]

def test_a_corrected_date_keeps_the_reasons_and_does_not_start_again(tg, ws, sid):
    ask(ws, sid); was = flow.stage(ws, sid)["plan"]; tg.msg(1, "3 days more"); tg.tap(1, f"c-material:{sid}"); tg.tap(1, f"c-done:{sid}")
    tg.msg(1, "Heavy rain, staff not able to come to site"); n = len(tg.said(1))
    tg.msg(1, f"work will resume on {db.nice(db.day(7)).replace(' ', '-')} and finish by {db.nice(db.day(9))}")
    said = tg.said(1)[n:]; assert len(said) == 1 and "Which stage" not in said[0] and "What is the reason" not in said[0] and db.nice(db.day(9)) in said[0]
    d = db.rows("SELECT * FROM delays"); assert len(d) == 1 and (d[0]["old"], d[0]["new"]) == (was, db.day(9)) and "material" in d[0]["kind"] and "Heavy rain" in d[0]["words"]
    assert "Heavy rain" in tg.said(5)[-1]

def test_only_a_resume_date_asks_for_the_finish(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "3 days more, labour short"); tg.msg(1, f"work will resume on {db.nice(db.day(7))}")
    assert flow.stage(ws, sid)["plan"] == db.day(3) and "When will it finish" in tg.said(1)[-1]
    tg.msg(1, db.nice(db.day(9))); assert flow.stage(ws, sid)["plan"] == db.day(9) and flow.last_delay(sid)["kind"] == "labour"

def test_the_conversation_stays_on_its_stage_unless_he_names_another_or_stops(tg, ws, sid):
    two = flow.add_stage(ws, "C", "7th floor slab", db.day(20)); ask(ws, sid); tg.msg(1, "3 days more, labour short")
    tg.msg(1, "4 days more"); assert flow.stage(ws, sid)["plan"] == db.day(4)
    tg.msg(1, "Tower C 2 days delay"); assert flow.stage(ws, two)["plan"] == db.day(22) and flow.stage(ws, sid)["plan"] == db.day(4)
    telegram.held.clear(); db.run("UPDATE messages SET at='2020-01-01 09:00'"); db.run("UPDATE people SET step=NULL"); tg.msg(1, "5 days more"); assert "Which stage" in tg.said(1)[-1]

def test_a_later_delay_is_a_new_one(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "3 days more, labour short"); db.run("UPDATE delays SET at='2020-01-01 09:00'")
    tg.msg(1, "5 days more"); assert len(db.rows("SELECT * FROM delays")) == 2 and "What is the reason" in tg.said(1)[-1]

def test_a_delay_is_asked_one_question_at_a_time(tg, ws, sid):
    ask(ws, sid); was = flow.stage(ws, sid)["plan"]; tg.tap(1, f"when:{sid}"); assert "What is the reason" in tg.said(1)[-1] and status(ws, sid) == "manager"
    tg.tap(1, f"c-material:{sid}"); tg.tap(1, f"c-labour:{sid}"); assert status(ws, sid) == "manager" and not flow.last_delay(sid), "a reason here is not Blocked"
    tg.tap(1, f"c-done:{sid}"); assert "When will it finish" in tg.said(1)[-1], "work that is only slow has no start date"
    tg.msg(1, "steel truck is stuck in Nashik"); assert "Added" in tg.said(1)[-1]
    tg.tap(1, f"e-7:{sid}"); s, d = flow.stage(ws, sid), flow.last_delay(sid)
    assert (s["status"], s["plan"], s["draft"]) == ("planned", db.day(7), None) and (d["old"], d["new"], d["kind"], d["words"], d["restart"]) == (was, db.day(7), "material,labour", "steel truck is stuck in Nashik", None)
    assert "Nashik" in tg.said(5)[-1] and "Work starts" not in tg.said(1)[-1]

def test_blocked_work_is_asked_when_it_starts_again(tg, ws, sid):
    ask(ws, sid); was = flow.stage(ws, sid)["plan"]; tg.tap(1, f"why:{sid}"); tg.tap(1, f"c-material:{sid}"); tg.tap(1, f"c-labour:{sid}"); tg.tap(1, f"c-done:{sid}")
    assert status(ws, sid) == "blocked" and "start again" in tg.said(1)[-1]
    tg.msg(1, "steel truck is stuck in Nashik"); assert "Added" in tg.said(1)[-1]
    tg.tap(1, f"r-3:{sid}"); assert "When will it finish" in tg.said(1)[-1]
    tg.tap(1, f"e-2:{sid}"); s, d = flow.stage(ws, sid), flow.last_delay(sid)
    assert (s["status"], s["plan"], s["draft"]) == ("planned", db.day(5), None) and (d["old"], d["new"], d["kind"], d["words"], d["restart"]) == (was, db.day(5), "material,labour", "steel truck is stuck in Nashik", db.day(3))
    assert f"Work starts {db.nice(db.day(3))}" in tg.said(1)[-1] and "ask you again" in tg.said(1)[-1] and "Nashik" in tg.said(5)[-1] and f"Work starts {db.nice(db.day(3))}" in tg.said(5)[-1]

def test_blocked_with_no_date_yet(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "steel not delivered"); assert "Told the CRM team" in tg.said(1)[-1] and "start again" in tg.said(1)[-1]
    tg.tap(1, f"r-x:{sid}"); assert "When you know" in tg.said(1)[-1] and status(ws, sid) == "blocked"
    tg.msg(1, "slab will finish by " + db.nice(db.day(9))); assert flow.stage(ws, sid)["plan"] == db.day(9) and flow.last_delay(sid)["kind"] == "material"

def test_he_can_change_one_answer(tg, ws, sid):
    ask(ws, sid); tg.msg(1, f"Reason: labour short\nStart Date: {db.nice(db.day(5))}\nEnd Date: {db.nice(db.day(7))}")
    d = flow.last_delay(sid); assert (d["new"], d["restart"], d["kind"]) == (db.day(7), db.day(5), "labour") and "ask you again" in tg.said(1)[-1], "all in one message needs no questions"
    db.run("UPDATE delays SET at='2020-01-01 09:00'")
    tg.tap(1, f"change:{sid}"); tg.tap(1, f"g-finish:{sid}"); tg.msg(1, db.nice(db.day(9))); assert flow.stage(ws, sid)["plan"] == db.day(9)
    tg.tap(1, f"change:{sid}"); tg.tap(1, f"g-restart:{sid}"); tg.msg(1, "tomorrow"); assert flow.last_delay(sid)["restart"] == db.day(1)
    tg.tap(1, f"change:{sid}"); tg.tap(1, f"g-cause:{sid}"); tg.tap(1, f"c-labour:{sid}"); tg.tap(1, f"c-drawings:{sid}"); tg.tap(1, f"c-done:{sid}")
    d = db.rows("SELECT * FROM delays"); assert len(d) == 1 and (d[0]["kind"], d[0]["restart"], d[0]["new"]) == ("drawings", db.day(1), db.day(9)) and "ask you again" in tg.said(1)[-1]

def test_a_finish_before_the_start_is_asked_again(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "labour nahi hai"); tg.msg(1, db.nice(db.day(6))); tg.msg(1, db.nice(db.day(4)))
    assert "before work starts" in tg.said(1)[-1] and status(ws, sid) == "blocked"
    tg.msg(1, db.nice(db.day(8))); assert flow.stage(ws, sid)["plan"] == db.day(8) and flow.last_delay(sid)["restart"] == db.day(6)

def test_a_late_reply_without_a_date_starts_the_questions(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "not finished, labour short"); assert "When will it finish" in tg.said(1)[-1]; tg.msg(1, "done today"); assert "4 photos" in tg.said(1)[-1], "he can still say it is finished"

def test_old_buttons_do_nothing_once_the_stage_moved_on(tg, ws, sid):
    ask(ws, sid)
    for b in ("e-7", "r-1", "ok", "change", "g-cause", "e-99", "r-x"): tg.tap(1, f"{b}:{sid}"); assert "moved on" in tg.said(1)[-1], b
    tg.msg(1, "3 days more, labour short"); quiet(sid, 1); talk.announce(flow.act(ws, sid, "crm", "ask")); assert flow.people(ws, "manager")[0]["step"] is None

def test_details_can_be_a_voice_note(tg, ws, sid, monkeypatch):
    monkeypatch.setenv("SPEECH_KEY", "k"); monkeypatch.setattr(telegram, "fetch", lambda f: b"x"); monkeypatch.setattr(calls, "transcribe", lambda d, n: "steel ka truck nahi aaya")
    ask(ws, sid); tg.msg(1, "3 days more"); tg.voice(1)
    assert flow.last_delay(sid)["words"] == "steel ka truck nahi aaya" and flow.last_delay(sid)["kind"] == "material"

def test_a_new_date_after_the_reason_question_still_counts_as_a_new_date(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "3 days more"); tg.msg(1, "1 week delay")
    assert flow.stage(ws, sid)["plan"] == db.day(10)

def test_a_call_can_be_undone_from_telegram_until_something_else_happens(tg, ws, sid):
    alerted(tg, ws, sid); tg.msg(1, **PDF); before = flow.stage(ws, sid)
    calls.log(before, "Asha", "drawings late, 5 more days"); assert not flow.stage(ws, sid)["cert_file"]
    tg.tap(1, f"unlog:{sid}"); assert status(ws, sid) == "planned", "only the CRM team can undo"
    tg.tap(5, f"unlog:{sid}"); assert flow.stage(ws, sid) == before and not flow.last_delay(sid) and "Undone" in tg.said(5)[-1]
    calls.log(flow.stage(ws, sid), "Asha", "5 more days"); ask(ws, sid)
    tg.tap(5, f"unlog:{sid}"); assert "cannot be undone" in tg.said(5)[-1] and status(ws, sid) == "manager"

def test_new_date_and_blocked_reach_the_crm_team(tg, ws, sid):
    ask(ws, sid); tg.tap(1, f"when:{sid}"); tg.msg(1, "3 days")
    s = flow.stage(ws, sid); assert (s["status"], s["plan"]) == ("planned", db.day(3)) and "delayed" in tg.said(5)[-1]
    ask(ws, sid); tg.tap(1, f"why:{sid}"); tg.msg(1, "steel not delivered")
    assert status(ws, sid) == "blocked" and "steel not delivered" in tg.said(5)[-1]
    tg.msg(1, "5 din lagenge"); assert flow.stage(ws, sid)["plan"] == db.day(5) and "What is the reason" not in tg.said(1)[-1]

def test_he_can_report_a_delay_before_he_is_asked(tg, ws):
    far = flow.add_stage(ws, "B", "8th floor slab", db.day(20))
    tg.msg(1, "ok"); assert "Nothing is waiting" in tg.said(1)[-1] and status(ws, far) == "planned"
    tg.msg(1, "1 week delay, drawings late"); tg.tap(1, f"pick:{far}")
    assert flow.stage(ws, far)["plan"] == db.day(27)
    assert "The project manager wrote first" in [h["detail"] for h in db.rows("SELECT detail FROM history")]

def test_two_open_stages_asks_which(tg, ws, sid):
    two = flow.add_stage(ws, "A", "9th floor slab", db.day(1)); ask(ws, sid); ask(ws, two)
    tg.msg(1, "done today", photos=4)
    assert "Which stage" in tg.said(1)[-1]
    tg.tap(1, f"pick:{two}"); assert len(flow.photos(flow.stage(ws, two))) == 4 and not flow.photos(flow.stage(ws, sid))

def test_other_people_cannot_answer(tg, ws, sid):
    ask(ws, sid)
    other = flow.new_workspace("Rival"); p = flow.add_person(other, "Eve", "manager"); db.run("UPDATE people SET chat_id=66 WHERE id=?", p)
    for chat in (5, 66, 99): tg.tap(chat, f"when:{sid}"); tg.tap(chat, f"pick:{sid}"); tg.msg(chat, "done today", photos=4)
    s = flow.stage(ws, sid); assert s["status"] == "manager" and not flow.photos(s)
    tg.msg(99, "/start wrong"); assert "invite link" in tg.said(99)[-1]

def test_not_joined_is_shown_then_delivered_on_joining(tg, ws, sid):
    db.run("UPDATE people SET chat_id=NULL, code='abc' WHERE role='manager'"); ask(ws, sid)
    assert "has not joined" in flow.stage(ws, sid)["question"]
    tg.join("manager", 1); assert "finished?" in tg.said(1)[-1] and not flow.stage(ws, sid)["question"]

def test_a_website_invite_does_not_work_in_telegram(tg, ws):
    db.run("UPDATE people SET code='web' WHERE role='sales'"); tg.msg(77, "/start web")
    assert "invite link" in tg.said(77)[-1] and db.row("SELECT code FROM people WHERE role='sales'")["code"] == "web"

def test_silence_for_one_day_alerts_the_crm_team_once(tg, ws, sid, monkeypatch):
    monkeypatch.setenv("REMINDER_HOUR", "0"); db.run("UPDATE people SET phone='98200 00000' WHERE role='manager'")
    ask(ws, sid); quiet(sid, 23); talk.clock()
    assert not any("No reply" in t for t in tg.said(5))
    quiet(sid, 24); talk.clock(); talk.clock()
    told = [t for t in tg.said(5) if "No reply from Dev for 1 day" in t]
    assert len(told) == 1 and "98200 00000" in told[0] and flow.stage(ws, sid)["alerted"]
    assert len([t for t in tg.said(1) if t.startswith("Reminder")]) <= 1
    tg.msg(1, "ok sir"); assert not flow.stage(ws, sid)["alerted"], "any reply stops the alert"

def alerted(tg, ws, sid):
    ask(ws, sid); quiet(sid, 25); todo = {"ask": [], "remind": [], "call": []}; talk.due(flow.stage(ws, sid), db.today().isoformat(), todo); daily.nobody(talk.contact(flow.stage(ws, sid)), todo["call"])

def test_call_is_logged_from_telegram_text(tg, ws, sid):
    alerted(tg, ws, sid); tg.msg(5, "Spoke to Dev. Drawings late, slab will finish in 5 days")
    s = flow.stage(ws, sid); c = db.row("SELECT * FROM calls")
    assert (s["status"], s["plan"]) == ("planned", db.day(5)) and "Drawings late" in c["summary"] and c["who"] == "Asha"
    assert "Logged the call" in tg.said(5)[-1] and "noted this from your call" in tg.said(1)[-1]

def test_call_is_logged_from_a_voice_note(tg, ws, sid, monkeypatch):
    alerted(tg, ws, sid); tg.msg(5, voice={"file_id": "v", "file_size": 9}); assert "type it" in tg.said(5)[-1]
    monkeypatch.setenv("SPEECH_KEY", "k"); monkeypatch.setattr(telegram, "fetch", lambda f: b"ogg")
    monkeypatch.setattr(calls, "transcribe", lambda data, name: "labour nahi hai, kaam band hai")
    tg.voice(5)
    assert status(ws, sid) == "blocked" and db.row("SELECT voice FROM calls")["voice"] == 1
    tg.msg(5, voice={"file_id": "v", "file_size": 20_000_000}); assert len(db.rows("SELECT 1 FROM calls")) == 1

def test_a_call_that_changes_nothing_gives_one_more_day(tg, ws, sid):
    alerted(tg, ws, sid); tg.msg(5, "He did not pick up")
    s = flow.stage(ws, sid); assert s["status"] == "manager" and not s["alerted"] and "wait for a reply until" in tg.said(5)[-1]

def test_a_call_never_makes_a_stage_ready(tg, ws, sid):
    alerted(tg, ws, sid); tg.msg(5, "Dev says slab finished yesterday")
    assert status(ws, sid) == "manager" and "Please send 4 photos" in tg.said(1)[-1]

def test_two_calls_waiting_asks_which(tg, ws, sid):
    two = flow.add_stage(ws, "A", "9th floor slab", db.day(1)); alerted(tg, ws, sid); alerted(tg, ws, two)
    tg.msg(5, "2 days more"); assert "Which call" in tg.said(5)[-1]
    tg.tap(5, f"pick:{two}"); assert status(ws, two) == "planned" and status(ws, sid) == "manager"

def test_clock_asks_on_fixed_dates_and_reminds_once_a_day(tg, ws, sid, monkeypatch):
    monkeypatch.setenv("REMINDER_HOUR", "0")
    locked = flow.add_stage(ws, "C", "Plinth", db.day(2), locked=True); talk.clock()
    assert status(ws, locked) == "manager" and status(ws, sid) == "draft"
    n = len(tg.out); talk.clock(); assert len(tg.out) == n
    tg.msg(1, "2 din aur lagenge"); talk.clock(); assert status(ws, locked) == "planned"
    db.run("UPDATE stages SET ask_on=? WHERE id=?", db.day(0), locked); talk.clock(); assert status(ws, locked) == "manager"
