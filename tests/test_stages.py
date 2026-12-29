"""Stages of a construction-linked plan, flats finished one by one, and the plan sent on Telegram."""
import pytest
from siteyes import db, excel, flow, stages, talk, telegram
from test_telegram import PDF, ask, status, tg
from test_excel import book, FAR
from test_door import Browser, app, asha

@pytest.mark.parametrize("name, kind", [("Booking amount", "money"), ("Agreement for sale", "money"), ("Excavation", "base"), ("Plinth", "base"), ("Basement 2", "base"), ("7th floor slab", "slab"), ("Floor 14 slab", "slab"), ("1st floor", "slab"),
    ("3rd floor brickwork", "walls"), ("External plaster", "walls"), ("Plumbing", "services"), ("Lift installation", "services"), ("3rd floor flooring and tiles", "inside"), ("Painting", "inside"), ("Doors and windows", "inside"),
    ("Outside work", "outside"), ("Possession", "outside"), ("Something new", None)])
def test_what_kind_of_stage(name, kind):
    assert stages.kind(name) == kind and stages.on_site(name) == (kind != "money") and (kind == "money" or stages.photos(name) and len(stages.labels(name)) == 4)

@pytest.mark.parametrize("text, flats", [("401-404", ["401", "402", "403", "404"]), ("401, 402 and 404", ["401", "402", "404"]), ("A-101 to 103", ["A-101", "A-102", "A-103"]), ("Flats 401/402", ["401", "402"]), ("18", []), ("", []), (None, [])])
def test_flat_numbers(text, flats): assert stages.flats(text) == flats

@pytest.fixture
def fl(ws): return flow.add_stage(ws, "B", "4th floor flooring", db.day(1), price=4, share=5, units=["401", "402", "403", "404"])

def test_photos_suit_the_stage(tg, ws, fl):
    ask(ws, fl); tg.tap(1, f"fin:{fl}"); tg.tap(1, f"u-all:{fl}"); assert "When did the work finish" in tg.said(1)[-1]
    tg.tap(1, f"d0:{fl}"); assert "bathroom or kitchen" in tg.said(1)[-1]

def test_only_the_finished_flats_go_ahead(tg, ws, fl):
    ask(ws, fl); tg.tap(1, f"fin:{fl}"); assert "Which flats" in tg.said(1)[-1]
    tg.tap(1, f"u-done:{fl}"); assert "Tap the finished flats" in tg.said(1)[-1]
    for u in ("401", "402", "403", "403"): tg.tap(1, f"u-{u}:{fl}")
    marks = [d for m, d in tg.out if m == "editMessageReplyMarkup"][-1]["reply_markup"]["inline_keyboard"]; assert [b["text"] for b in marks[0]] == ["✓ 401", "✓ 402", "403", "404"]
    tg.tap(1, f"u-done:{fl}"); s = flow.stage(ws, fl); rest = db.row("SELECT * FROM stages WHERE id<>?", fl)
    assert (s["name"], s["flats"], s["amount"], s["price"]) == ("4th floor flooring, flats 401, 402", 2, .1, 2)
    assert (rest["name"], rest["flats"], rest["amount"], rest["status"], rest["plan"]) == ("4th floor flooring, flats 403, 404", 2, .1, "planned", db.day(7)) and "403, 404" in " ".join(tg.said(1)[-2:])
    tg.tap(1, f"d0:{fl}"); tg.msg(1, photos=4); tg.msg(1, **PDF); assert status(ws, fl) == "crm" and status(ws, rest["id"]) == "planned" and "flats 401, 402" in tg.said(5)[-1]
    ask(ws, rest["id"]); tg.tap(1, f"fin:{rest['id']}"); tg.msg(1, "403"); assert "4th floor flooring, flat 404" in [x["name"] for x in db.rows("SELECT name FROM stages")]

def test_flats_can_be_typed_with_the_news(tg, ws, fl):
    ask(ws, fl); tg.msg(1, "401 and 403 done yesterday"); s = flow.stage(ws, fl)
    assert s["units"] == "401,403" and s["done_on"] == db.day(-1) and "4 photos" in tg.said(1)[-1]

def test_done_without_flats_asks_which(tg, ws, fl):
    ask(ws, fl); tg.msg(1, "done yesterday"); assert "Which flats" in tg.said(1)[-1]
    tg.msg(1, "all"); assert flow.stage(ws, fl)["units"] == "401,402,403,404" and "4 photos" in tg.said(1)[-1] and len(db.rows("SELECT 1 FROM stages")) == 1

def test_a_delay_does_not_ask_for_flats(tg, ws, fl):
    ask(ws, fl); tg.msg(1, "3 days more, labour short"); assert flow.stage(ws, fl)["plan"] == db.day(3) and "flats are finished" not in " ".join(tg.said(1))

def test_a_split_stage_is_not_added_again_from_excel(tg, ws, fl):
    ask(ws, fl); tg.msg(1, "401 done yesterday"); n = len(db.rows("SELECT 1 FROM stages"))
    out = excel.load(ws, "p.xlsx", book(["Tower", "Milestone", "Planned Date"], ["B", "4th floor flooring", FAR])); assert out["added"] == 0 and len(db.rows("SELECT 1 FROM stages")) == n

def test_a_plan_with_every_kind_of_stage(ws):
    out = excel.load(ws, "p.xlsx", book(["Tower", "Milestone", "Planned Date", "Flat price (cr)", "Flat numbers", "CLP %"], ["", "Booking", None, 1, None, 10], ["C", "Agreement", FAR, 1, None, 10],
        ["C", "Plinth", FAR, 1, "18", 15], ["C", "4th floor brickwork", FAR, 1, "401-404", 5], ["C", "Possession", FAR, 1, "18", 5]))
    got = {s["name"]: (s["flats"], s["units"], s["amount"]) for s in db.rows("SELECT * FROM stages")}
    assert got == {"Plinth": (18, None, 2.7), "4th floor brickwork": (4, "401,402,403,404", .2), "Possession": (18, None, .9)} and [("no work on site" in x) for x in out["skipped"]] == [True, True]

def test_the_project_manager_can_send_the_plan(tg, ws, monkeypatch):
    monkeypatch.setattr(telegram, "fetch", lambda f: book(["Tower", "Milestone", "Planned Date"], ["C", "Plinth", FAR], ["C", "Brickwork", "soon"]))
    tg.msg(1, document={"file_id": "x", "file_name": "Plan.xlsx", "file_size": 9})
    assert "1 stage added" in tg.said(1)[-1] and "date not understood" in tg.said(1)[-1] and "sent a new plan" in tg.said(5)[-1] and db.row("SELECT * FROM stages")["name"] == "Plinth"
    tg.msg(1, document={"file_id": "x", "file_name": "Plan.xlsx", "file_size": 9_000_000}); assert "over 5 MB" in tg.said(1)[-1]
    monkeypatch.setattr(telegram, "fetch", lambda f: b"nope"); tg.msg(1, document={"file_id": "x", "file_name": "Plan.xlsx"}); assert "could not be read" in tg.said(1)[-1]
    n = len(tg.said(1)); tg.msg(5, document={"file_id": "x", "file_name": "Plan.xlsx"}); assert len(tg.said(1)) == n, "only the project manager's file is read here"

def test_the_certificate_can_come_later(tg, ws, sid):
    db.run("UPDATE workspaces SET cert='later'"); ask(ws, sid); tg.msg(1, "done yesterday"); tg.msg(1, photos=4)
    assert status(ws, sid) == "crm" and "when you have it" in tg.said(1)[-1] and "certificate" not in tg.said(5)[-1]
    tg.msg(1, **PDF); assert flow.stage(ws, sid)["cert_file"] and status(ws, sid) == "crm" and "certificate" in tg.said(5)[-1] and "saved" in tg.said(1)[-1]

def test_a_project_without_certificates_never_asks(tg, ws, sid):
    db.run("UPDATE workspaces SET cert='none'"); ask(ws, sid); tg.msg(1, "done yesterday"); tg.msg(1, photos=4)
    assert status(ws, sid) == "crm" and "certificate" not in " ".join(tg.said(1))

def test_certificate_setting_and_booking_on_the_website(app, asha):
    assert "Wait for it before a demand" in asha.c.get("/account").text
    assert "Saved." in asha.form("/account", what="cert", cert="later").text and db.row("SELECT cert FROM workspaces")["cert"] == "later"
    asha.form("/account", what="cert", cert="nonsense"); assert db.row("SELECT cert FROM workspaces")["cert"] == "later"
    bad = asha.api("stage", tower="B", name="Booking", plan=db.day(5)); assert bad.status_code == 409 and "no work on site" in bad.json["error"]
    i = asha.api("stage", tower="B", name="4th floor painting", plan=db.day(5), units="401-404", each=1, share=5).json["items"][0]; assert (i["flats"], i["amt"], i["units"]) == (4, .2, "401,402,403,404")
