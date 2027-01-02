"""The story on the home page is a real conversation: the app is asked the same things and must say the same."""
import re
from datetime import datetime
from pathlib import Path
import pytest
from siteyes import db, flow, rules, talk
from test_telegram import PDF, tg       # noqa: F401

def test_the_home_page_shows_what_the_app_really_says(tg, ws, monkeypatch):
    page = Path("siteyes/static/site.html").read_text(encoding="utf-8")
    story = re.sub(r"<small>.*?</small>", "", page.replace("’", "'")[page.index('id="how"'):page.index('id="ask"')])
    at = lambda d, h: monkeypatch.setattr(db, "now", lambda: datetime(2027, 1, d, h, 0, tzinfo=db.IST))
    says = lambda chat, text: text in tg.said(chat)[-1] and text in story
    at(10, 10); sid = flow.add_stage(ws, "B", "7th floor slab", "2027-01-10", 1.9, 18); talk.announce(flow.act(ws, sid, "crm", "ask"))
    assert says(1, "Is Tower B, 7th floor slab finished?")
    tg.msg(1, "labour kam hai, time lagega"); assert says(1, "When will it finish?")
    tg.msg(1, "15 tak ho jayega"); assert says(5, "Tower B, 7th floor slab is delayed. Was 10 Jan, now 15 Jan.")
    n = len(tg.said(1)); at(14, 9); talk.clock(); assert len(tg.said(1)) == n, "it waits for the day he gave"
    at(15, 9); talk.clock(); assert len(tg.said(1)) == n + 1 and says(1, "Is Tower B, 7th floor slab finished?"), "nobody pressed anything"
    tg.msg(1, "ho gaya, kal cast hua", photos=4); assert says(1, "Got the photos. Last thing: send the architect's certificate, as a PDF or a photo.")
    tg.msg(1, "AC-042", **PDF); assert says(5, "Tower B, 7th floor slab is ready for demand. ₹1.9 cr from 18 flats is waiting.")
    for words in ("labour kam hai, time lagega", "15 tak ho jayega", "ho gaya, kal cast hua"): assert words in story

@pytest.mark.parametrize("text, want", [("15 tak ho jayega", ("later", 15)), ("15 tak", ("later", 15)), ("by 15", ("later", 15)), ("by the 15th", ("later", 15)), ("15 ko khatam hoga", ("later", 15)),
    ("15 तक हो जाएगा", ("later", 15)), ("8 ko ho gaya", ("finished", 8)), ("floor 7 tak ho gaya", ("finished", None)), ("7 tak ho gaya", ("finished", None)), ("5th floor tak ho jayega", ("later", None)), ("by 15 labour will come", ("later", None))])
def test_a_day_without_its_month(monkeypatch, text, want):
    monkeypatch.setattr(db, "now", lambda: datetime(2027, 1, 10, 10, 0, tzinfo=db.IST)); kind, when = rules.read(text)
    assert (kind, when and when.day) == want
