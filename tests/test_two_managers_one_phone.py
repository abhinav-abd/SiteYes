"""Two project managers on one phone, each with an open question. From a real chat on 2 Jan, 16:43."""
from siteyes import db, flow
from siteyes.web import story
from test_telegram import ask, status, tg       # noqa: F401

def both(tg, ws, sid):
    """Dev has an old open question on Tower B. Then John joins on the same phone for Tower A."""
    ask(ws, sid); tg.tap(1, f"why:{sid}"); tg.tap(1, f"c-other:{sid}")
    john = flow.add_person(ws, "John", "manager", "A"); db.run("UPDATE people SET code='j' WHERE id=?", john)
    a = flow.add_stage(ws, "A", "Flooring and tiles", db.day(1)); ask(ws, a); tg.msg(1, "/start j"); return a

def test_what_he_types_goes_to_the_question_he_was_just_asked(tg, ws, sid):
    a = both(tg, ws, sid); was = flow.stage(ws, sid)["blocked"]
    tg.tap(1, f"when:{a}"); tg.tap(1, f"c-other:{a}"); tg.msg(1, "Labour strike")
    assert "Labour strike" in (flow.stage(ws, a)["draft"] or "") and flow.stage(ws, sid)["blocked"] == was, "nothing may land on the other tower"
    assert "Tower A, Flooring and tiles" in tg.said(1)[-1] and "When will it finish" in tg.said(1)[-1]
    tg.msg(1, "7 din"); s = flow.stage(ws, a); assert (s["status"], s["plan"]) == ("planned", db.day(7)) and status(ws, sid) == "blocked"
    d = flow.last_delay(a); assert (d["kind"], d["words"]) == ("labour", "Labour strike") and "Reason: labour strike." in tg.said(1)[-1]
    assert ("John", "Labour strike") in [(x["who"], x["detail"]) for x in story(flow.stage(ws, a))]
