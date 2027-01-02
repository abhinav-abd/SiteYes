"""One phone used as both the CRM team and the project manager, as in a trial. From a real chat on 2 Jan."""
from siteyes import db, flow
from test_telegram import ask, status, tg       # noqa: F401

NAME = "Tower B, 7th floor slab"

def start(tg):
    db.run("UPDATE people SET chat_id=1 WHERE role='crm'")
    db.run("UPDATE people SET tgcode='again' WHERE role='crm'")
    tg.msg(1, "/start again")

def labels(tg): return [b["text"] for row in tg.out[-1][1]["reply_markup"]["inline_keyboard"] for b in row]

def test_an_unclear_reply_is_asked_again_by_name(tg, ws, sid):
    ask(ws, sid); start(tg); assert "also the project manager" in tg.said(1)[-1]
    tg.msg(1, "Ok"); assert tg.said(1)[-1] == f"Is {NAME} finished? Tap one, or type the new date." and labels(tg) == ["Finished", "Not yet", "Blocked"]
    for what in ("when", "why", "fin"):
        tg.tap(1, f"{what}:{sid}"); assert tg.said(1)[-1].startswith(NAME + ":\n"), what

def test_other_asks_what_it_is(tg, ws, sid):
    ask(ws, sid); start(tg); tg.tap(1, f"why:{sid}"); tg.tap(1, f"c-other:{sid}")
    told, asked = tg.said(1)[-2:]
    assert told.startswith(f"For the CRM team:\n{NAME} is blocked") and "Other" not in told and "type it in a few words" in asked
    tg.msg(1, "Ok"); assert "type it in a few words" in tg.said(1)[-1], "Ok is not a reason"
    tg.msg(1, "Rain"); s = flow.stage(ws, sid)
    assert s["blocked"] == "Rain" and status(ws, sid) == "blocked" and "reason: Rain." in " ".join(tg.said(1)) and "start again" in tg.said(1)[-1]

def test_other_next_to_a_usual_reason(tg, ws, sid):
    ask(ws, sid); tg.tap(1, f"why:{sid}"); tg.tap(1, f"c-labour:{sid}"); assert "more than one" in tg.said(1)[-1]
    tg.tap(1, f"c-other:{sid}"); assert "type it in a few words" in tg.said(1)[-1]
    tg.msg(1, "Strike"); assert flow.stage(ws, sid)["blocked"] == "Labour. Strike"

def test_two_phones_stay_as_they_were(tg, ws, sid):
    ask(ws, sid); tg.tap(1, f"why:{sid}"); tg.tap(1, f"c-labour:{sid}")
    assert tg.said(5)[-1].startswith(f"{NAME} is blocked: Labour")
