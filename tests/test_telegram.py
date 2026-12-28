"""The whole flow over a fake Telegram."""
import pytest
from siteyes import db, flow, talk, telegram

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
        def said(self, chat): return [d["text"] for m, d in self.out if m == "sendMessage" and d["chat_id"] == chat]
    t = T(); t.out = []
    telegram.held.clear()
    monkeypatch.setattr(telegram, "api", t.api)
    monkeypatch.setattr(telegram, "save", lambda f, ext="jpg": f"{f}.{ext}")
    monkeypatch.setattr(talk, "send", telegram.send)
    for i, r in enumerate(("engineer", "architect", "vp", "manager")): t.join(r, i + 1)
    return t

PDF = {"document": {"file_id": "cert1", "mime_type": "application/pdf"}}

def ask(ws, sid): talk.announce(flow.act(ws, sid, "crm", "ask"))
def status(ws, sid): return flow.stage(ws, sid)["status"]

def test_photos_to_ready_for_demand(tg, ws, sid):
    ask(ws, sid)
    assert "Is Tower B, 7th floor slab finished?" in tg.said(1)[-1]
    tg.msg(1, "ho gaya, kal cast hua", photos=4)
    s = flow.stage(ws, sid)
    assert (s["status"], s["finished"]) == ("architect", db.day(-1))
    assert "finished " + db.nice(db.day(-1)) in tg.said(1)[-1]
    assert [d for m, d in tg.out if m == "sendMediaGroup" and d["chat_id"] == 2 and len(d["media"]) == 4]
    tg.msg(2, "AC-042", **PDF)
    assert status(ws, sid) == "vp" and "AC-042" in tg.said(3)[-1]
    assert [1 for m, d in tg.out if m == "sendDocument" and d["chat_id"] == 3]
    tg.tap(3, f"yes:{sid}")
    assert status(ws, sid) == "crm"
    n = len(db.rows("SELECT 1 FROM history"))
    tg.tap(3, f"yes:{sid}")
    assert "already moved on" in tg.said(3)[-1] and len(db.rows("SELECT 1 FROM history")) == n

def test_fewer_than_four_photos_is_refused(tg, ws, sid):
    ask(ws, sid)
    tg.msg(1, "done today", photos=3)
    assert status(ws, sid) == "engineer" and "1 more" in tg.said(1)[-1]
    tg.msg(1, photos=1)
    assert status(ws, sid) == "architect"

def test_photos_without_words_or_with_old_words_ask_for_the_date(tg, ws, sid):
    ask(ws, sid)
    tg.msg(1, "done today", photos=3)
    db.run("UPDATE messages SET at='2020-01-01 10:00'")
    tg.msg(1, photos=1)
    assert status(ws, sid) == "engineer" and "date" in tg.said(1)[-1]
    tg.msg(1, "yesterday")
    assert flow.stage(ws, sid)["finished"] == db.day(-1)

def test_only_the_right_person_can_act(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "finished today", photos=4)
    for chat in (1, 3, 4, 99):
        tg.tap(chat, f"yes:{sid}"); tg.msg(chat, "AC-1", **PDF)
        assert status(ws, sid) == "architect"
    other = flow.new_workspace("Rival"); p = flow.add_person(other, "Eve", "vp")
    db.run("UPDATE people SET chat_id=66 WHERE id=?", p)
    tg.msg(2, "AC-1", **PDF); tg.tap(66, f"yes:{sid}")
    assert status(ws, sid) == "vp"

def test_certificate_needs_file_and_number(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "finished today", photos=4)
    tg.msg(2, "AC-042"); assert status(ws, sid) == "architect"
    tg.msg(2, document={"file_id": "z", "mime_type": "application/zip"}); assert "PDF" in tg.said(2)[-1]
    tg.msg(2, **PDF); assert "number" in tg.said(2)[-1]
    tg.msg(2, "AC-042"); assert flow.stage(ws, sid)["cert_file"] == "doc:cert1:cert1.pdf"

def test_send_back_blocked_and_new_date(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "finished today", photos=4)
    tg.tap(2, f"back:{sid}"); tg.msg(2, "Photos not clear")
    assert status(ws, sid) == "engineer" and "Photos not clear" in tg.said(1)[-1]
    tg.tap(1, f"when:{sid}"); tg.msg(1, "3 days")
    s = flow.stage(ws, sid); assert (s["status"], s["plan"]) == ("planned", db.day(3))
    ask(ws, sid); tg.tap(1, f"why:{sid}"); tg.msg(1, "steel not delivered")
    assert status(ws, sid) == "blocked" and "steel not delivered" in tg.said(4)[-1]

def test_two_open_stages_asks_which(tg, ws, sid):
    two = flow.add_stage(ws, "A", "9th floor slab", db.day(1))
    ask(ws, sid); ask(ws, two)
    tg.msg(1, "done today", photos=4)
    assert "Which stage" in tg.said(1)[-1] and status(ws, two) == status(ws, sid) == "engineer"
    tg.tap(1, f"pick:{two}")
    assert status(ws, two) == "architect" and status(ws, sid) == "engineer"

def test_not_joined_is_shown_then_delivered_on_joining(tg, ws, sid):
    db.run("UPDATE people SET chat_id=NULL, code='abc' WHERE ws=? AND role='architect'", ws)
    ask(ws, sid); tg.msg(1, "finished today", photos=4)
    assert "has not joined" in flow.stage(ws, sid)["question"]
    tg.join("architect", 2)
    assert "Can you certify" in tg.said(2)[-1] and not flow.stage(ws, sid)["question"]

def test_strangers_and_used_links(tg, ws, sid):
    tg.msg(99, "hello"); assert "invite link" in tg.said(99)[-1]
    tg.msg(99, "/start wrong"); assert "invite link" in tg.said(99)[-1]

def test_clock(tg, ws, sid, monkeypatch):
    monkeypatch.setenv("REMINDER_HOUR", "0")
    locked = flow.add_stage(ws, "C", "Plinth", db.day(2), locked=True)
    talk.clock()
    assert status(ws, locked) == "engineer" and status(ws, sid) == "draft"
    db.run("UPDATE stages SET due=? WHERE id=?", db.day(-1), locked)
    talk.clock(); n = len(tg.out); talk.clock()
    assert len(tg.out) == n, "at most once a day"
    assert "was due" in tg.said(1)[-1] and not any("is late with" in t for t in tg.said(4))
    db.run("UPDATE stages SET due=?, reminded=NULL WHERE id=?", db.day(-2), locked)
    talk.clock()
    assert "is late with the engineer" in tg.said(4)[-1], "the manager is told on the second day"

def test_after_a_new_date_the_engineer_is_asked_on_that_day_only(tg, ws, sid, monkeypatch):
    monkeypatch.setenv("REMINDER_HOUR", "0")
    ask(ws, sid); tg.msg(1, "2 din aur lagenge"); talk.clock()
    assert status(ws, sid) == "planned"
    db.run("UPDATE stages SET ask_on=? WHERE id=?", db.day(0), sid); talk.clock()
    assert status(ws, sid) == "engineer"
