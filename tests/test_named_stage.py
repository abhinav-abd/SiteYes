"""He names a floor. It must never be recorded on another one. Found by the red team."""
from siteyes import db, flow
from test_telegram import PDF, ask, status, tg       # noqa: F401

def two(ws, sid):
    other = flow.add_stage(ws, "B", "8th floor slab", db.day(1)); ask(ws, sid); ask(ws, other); return other

def test_another_floor_is_asked_about_not_guessed(tg, ws, sid):
    other = two(ws, sid); tg.tap(1, f"fin:{sid}"); tg.msg(1, photos=4); tg.msg(1, "8th floor is finished today")
    assert tg.said(1)[-1] == "Which stage is this about?" and flow.stage(ws, sid)["done_on"] is None and flow.stage(ws, other)["done_on"] is None
    tg.tap(1, f"pick:{other}"); assert flow.stage(ws, other)["done_on"] == db.day(0) and flow.stage(ws, sid)["done_on"] is None
    assert tg.said(1)[-1].startswith("Tower B, 8th floor slab, finished "), "he sees which stage and which date was taken"

def test_a_named_floor_is_used_when_nothing_is_open(tg, ws, sid):
    other = two(ws, sid); tg.msg(1, "Tower B 8th floor slab 3 din lagenge"); assert status(ws, other) == "planned" and flow.stage(ws, other)["plan"] == db.day(3) and status(ws, sid) == "manager"

def test_a_floor_that_is_not_on_the_list(tg, ws, sid):
    two(ws, sid); tg.msg(1, "12th floor ho gaya"); assert tg.said(1)[-1] == "Which stage is this about?" and status(ws, sid) == "manager" and not flow.stage(ws, sid)["done_on"]

def test_other_floors_inside_a_reason_do_not_interrupt(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "3 days more"); tg.msg(1, "labour shifted to 3rd floor"); assert "Which stage" not in tg.said(1)[-1] and flow.last_delay(sid)["kind"] == "labour"
    assert flow.stage(ws, sid)["plan"] == db.day(3)
