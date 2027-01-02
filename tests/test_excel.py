import datetime, io
import pytest
from openpyxl import Workbook
from siteyes import db, excel, flow, web
from siteyes.flow import Refused
from siteyes.web import create_app
from test_web import Visitor

@pytest.fixture(autouse=True)
def limits(): web.hits.clear()

def book(*rows, notes=True):
    w = Workbook()
    if notes: w.active["A1"] = "Read me first"; s = w.create_sheet("Plan")
    else: s = w.active
    for r in rows: s.append(r)
    out = io.BytesIO(); w.save(out); return out.getvalue()

HEAD = ["S.No", "Tower", "Milestone", "Planned Date", "Demand Amount", "Units"]
FAR = datetime.date.today() + datetime.timedelta(days=60)

def test_a_builders_file(ws, sid):
    flow.act(ws, sid, "crm", "ask")
    later = flow.add_stage(ws, "B", "8th floor slab", db.day(30))
    out = excel.load(ws, "Plan.XLSX", book(["Green Acres plan"], [], HEAD, [1, "Tower C", "2nd floor slab", FAR, 10000000, 12], [2, "E", "Plinth", FAR.strftime("%d/%m/%Y"), "85 lakh", 10],
        [3, "D", "Floor 14 slab", datetime.datetime.combine(FAR, datetime.time()), "2.4 Cr", 24.0], [4, "D", "15th floor slab", None, 2.4, 24], [5, "B", "8th floor slab", FAR, 1.9, 18],
        [6, "B", "7th floor slab", FAR, 1.9, 18], [7, "c", "2nd Floor Slab", FAR], [8, None, "x", FAR], [9, "F", "Brickwork", "31/02/2027"], [10, 9, "1st floor slab", FAR]))
    assert (out["added"], out["moved"]) == (4, 1)
    assert [x.split(": ")[1] for x in out["skipped"]] == ["no planned date", "already in progress", "listed twice", "no tower", "date not understood"]
    assert out["skipped"][0].startswith("Row 7, Tower D, 15th floor slab")
    got = {(s["tower"], s["name"]): (s["amount"], s["flats"]) for s in db.rows("SELECT * FROM stages")}
    assert got["C", "2nd floor slab"] == (1, 12) and got["E", "Plinth"] == (.85, 10) and got["D", "Floor 14 slab"] == (2.4, 24) and ("9", "1st floor slab") in got
    assert flow.stage(ws, sid)["status"] == "manager" and flow.stage(ws, later)["plan"] == FAR.isoformat()
    assert excel.undo(ws) == 0 and flow.stage(ws, later)["plan"] == db.day(30) and len(db.rows("SELECT 1 FROM stages")) == 2
    with pytest.raises(Refused): excel.undo(ws)

def test_undo_keeps_what_was_already_sent(ws):
    excel.load(ws, "a.csv", b"Tower,Stage,Date\nA,1st floor,01/01/2030\nA,2nd floor,02/01/2030")
    flow.act(ws, 1, "crm", "ask"); assert excel.undo(ws) == 1 and len(db.rows("SELECT 1 FROM stages")) == 1

@pytest.mark.parametrize("value,want", [("15-Jan-2027", (2027, 1, 15)), ("3/4/27", (2027, 4, 3)), ("2027-01-05", (2027, 1, 5)), ("1st March 2027", (2027, 3, 1)), (46400, (2027, 1, 13)), ("soon", None), ("40/1/2027", None), ("", None), (12, None)])
def test_dates_are_day_first(value, want): assert excel.day(value) == (datetime.date(*want) if want else None)

@pytest.mark.parametrize("value,head,want", [("₹1,90,00,000", "Amount", 1.9), (210, "Amount (lakh)", 2.1), ("Rs. 85 lakh", "", .85), ("2.4 Cr", "", 2.4), (1.9, "Value", 1.9), ("tbc", "", 0), (None, "", 0), ("50L", "Amount in crore", .5)])
def test_amounts(value, head, want): assert excel.crore(value, head) == want

@pytest.mark.parametrize("name,data,words", [("a.xlsx", b"nope", "could not be read"), ("a.xls", b"x", "Save the file as"), ("a.csv", b"a,b\n1,2", "three columns"), ("a.pdf", b"x", "Save the file as")])
def test_bad_files_say_why(ws, name, data, words):
    with pytest.raises(Refused, match=words): excel.load(ws, name, data)

def test_upload_through_the_website():
    app = create_app(); v = Visitor(app); v.ok("sample")
    def send(who, name="p.xlsx", data=None, **more): return who.c.post("/api/upload", data={"file": (io.BytesIO(data or book(HEAD, [1, "Z", "3rd floor slab", FAR, 1, 9])), name), **more}, headers={"X-SiteYes": "1"})
    r = send(v); assert r.json["upload"]["added"] == 1 and any(i["m"] == "Tower Z, 3rd floor slab" for i in r.json["items"])
    assert send(v, **{"as": "sales"}).status_code == 409
    assert v.c.post("/api/upload", data={"sample": "1"}).status_code == 403, "another site cannot upload"
    assert send(v, data=b"x" * 5_100_000).status_code == 413
    r = v.c.post("/api/upload", data={"sample": "1"}, headers={"X-SiteYes": "1"}).json["upload"]
    assert r["added"] == 3 and len(r["skipped"]) == 3 and "no work on site" in r["skipped"][0]
    assert v.ok("upload/undo")["kept"] == 0

def one(ws, head, *row):
    out = excel.load(ws, "p.xlsx", book(["Tower", "Milestone", "Planned Date", *head], ["C", "Plinth", FAR, *row]))
    s = db.row("SELECT * FROM stages WHERE ws=? AND name='Plinth'", ws); db.run("DELETE FROM stages WHERE id=?", s["id"])
    return s["amount"], s["share"], out["skipped"]

def test_the_demand_is_the_stages_share_of_the_flat_price(ws):
    assert one(ws, ["Flat price (cr)", "Flats sold", "CLP %"], 1, 18, 10)[:2] == (1.8, 10)
    assert one(ws, ["Agreement value", "Units", "Share"], 180000000, 18, .1)[:2] == (1.8, 10), "a cell formatted as 10%"
    assert one(ws, ["Flats", "Price per flat", "Share %"], 18, "1 cr", "7.5%")[:2] == (1.35, 7.5)
    assert one(ws, ["Demand %", "Demand amount", "Flats"], 10, 1.8, 18)[:2] == (1.8, 0), "already the demand"
    assert one(ws, ["% complete", "Amount (cr)", "Flats"], 40, 1.8, 18)[:2] == (1.8, 0)

def test_a_full_price_is_never_shown_as_the_demand(ws):
    amount, _, notes = one(ws, ["Flat price (cr)", "Flats"], 1, 18); assert amount == 0 and "no share" in notes[0]
    amount, _, notes = one(ws, ["Flat price (cr)", "Share %"], 1, 10); assert amount == 0 and "no number of flats" in notes[0]

def test_the_last_upload_can_be_undone_later_without_losing_work(ws, sid):
    from siteyes import talk
    assert excel.last(ws) is None
    db.run("UPDATE stages SET status='planned' WHERE id=?", sid)
    rows = [["C", f"{n}th floor slab", FAR] for n in (4, 5, 6, 7)]
    excel.load(ws, "p.xlsx", book(["Tower", "Milestone", "Planned Date"], *rows, ["B", "7th floor slab", FAR])); up = excel.last(ws); assert (up["added"], up["moved"]) == (4, 1)
    ids = [s["id"] for s in db.rows("SELECT id FROM stages WHERE tower='C' ORDER BY id")]
    flow.act(ws, ids[0], "crm", "ask"); flow.act(ws, ids[0], "siteyes", "delay", plan=db.day(5), words="labour short")       # planned again, but he has replied
    from siteyes import calls; calls.log(flow.stage(ws, ids[1]), "Asha", "all fine")
    flow.act(ws, sid, "crm", "plan", plan=db.day(9))
    up = excel.last(ws); assert (up["added"], up["moved"]) == (2, 0)
    assert excel.undo(ws) == 2 and flow.stage(ws, sid)["plan"] == db.day(9), "a date changed since then stays"
    assert [s["id"] for s in db.rows("SELECT id FROM stages WHERE tower='C' ORDER BY id")] == ids[:2] and excel.last(ws) is None

def test_a_removed_stage_is_not_counted_as_worked_on(ws):
    excel.load(ws, "p.xlsx", book(["Tower", "Milestone", "Planned Date"], ["C", "Plinth", FAR], ["C", "Brickwork", FAR])); flow.remove(ws, 1)
    assert excel.last(ws)["added"] == 1 and excel.undo(ws) == 0

def test_dates_far_away_show_the_year():
    assert db.nice(db.day(20)).count(" ") == 1 and db.nice(db.day(400)).endswith(db.day(400)[:4])
    from siteyes import rules
    assert rules.read("finish by 10-Jan-2030")[1] == datetime.date(2030, 1, 10) and rules.read("slab by Feb 3 2030")[1] == datetime.date(2030, 2, 3) and rules.read("by " + db.nice(db.day(300)))[1].isoformat() == db.day(300)
